import base64
import io
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from tkinter import BooleanVar, END, LEFT, RIGHT, BOTH, X, Y
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

try:
    from google import genai
except ModuleNotFoundError:
    genai = None


APP_TITLE = "Book Cover Generator"
OUTPUT_DIR = Path("output")
TEXT_MODEL = "gemini-3.0-flash-preview"  # можно заменить на gemini-3-flash, когда модель доступна в API
IMAGE_MODEL = "gemini-2.5-flash-image"


@dataclass
class GeneratedPrompt:
    safe_prompt: str
    rationale: str


class CoverGeneratorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1100x760")

        self.client = None
        self.original_image: Image.Image | None = None
        self.edited_image: Image.Image | None = None
        self.preview_photo = None
        self.latest_output_path: Path | None = None

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        self._build_ui()

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=12)
        top.pack(fill=X)

        ttk.Label(top, text="GEMINI_API_KEY:").pack(side=LEFT)
        self.api_key_var = tk.StringVar(value=os.getenv("GEMINI_API_KEY", ""))
        self.api_entry = ttk.Entry(top, textvariable=self.api_key_var, width=70, show="*")
        self.api_entry.pack(side=LEFT, padx=8)

        ttk.Button(top, text="Подключить API", command=self.connect_api).pack(side=LEFT)

        prompt_frame = ttk.LabelFrame(self.root, text="Запрос на обложку", padding=12)
        prompt_frame.pack(fill=X, padx=12, pady=(8, 4))

        self.prompt_text = tk.Text(prompt_frame, height=6, wrap="word")
        self.prompt_text.pack(fill=BOTH)
        self.prompt_text.insert(
            END,
            "Пример: атмосферная обложка фэнтези-книги про город в облаках, мягкий свет, кинематографично",
        )

        actions = ttk.Frame(self.root, padding=(12, 4))
        actions.pack(fill=X)
        self.generate_btn = ttk.Button(actions, text="Сгенерировать обложку", command=self.generate_cover)
        self.generate_btn.pack(side=LEFT)

        self.status_var = tk.StringVar(value="Готово")
        ttk.Label(actions, textvariable=self.status_var).pack(side=RIGHT)

        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=BOTH, expand=True)

        left = ttk.Frame(main)
        left.pack(side=LEFT, fill=BOTH, expand=True)

        ttk.Label(left, text="Предпросмотр").pack(anchor="w")
        self.image_label = ttk.Label(left)
        self.image_label.pack(fill=BOTH, expand=True)

        right = ttk.LabelFrame(main, text="Редактирование (без AI)", padding=10)
        right.pack(side=RIGHT, fill=Y)

        ttk.Label(right, text="Название книги").pack(anchor="w")
        self.title_var = tk.StringVar(value="")
        ttk.Entry(right, textvariable=self.title_var, width=34).pack(fill=X, pady=(0, 8))

        ttk.Label(right, text="Подпись/пометка").pack(anchor="w")
        self.note_var = tk.StringVar(value="")
        ttk.Entry(right, textvariable=self.note_var, width=34).pack(fill=X, pady=(0, 8))

        self.badge_18_var = BooleanVar(value=False)
        self.badge_explicit_var = BooleanVar(value=False)
        ttk.Checkbutton(right, text="Добавить бейдж 18+", variable=self.badge_18_var).pack(anchor="w")
        ttk.Checkbutton(
            right,
            text="Добавить бейдж 'Нецензурный контент'",
            variable=self.badge_explicit_var,
        ).pack(anchor="w")

        ttk.Button(right, text="Применить правки", command=self.apply_edits).pack(fill=X, pady=(10, 4))
        ttk.Button(right, text="Сохранить изображение", command=self.save_image).pack(fill=X)

        prompt_box = ttk.LabelFrame(self.root, text="Промт для Gemini 2.5 Flash-Image", padding=10)
        prompt_box.pack(fill=BOTH, padx=12, pady=(0, 12))
        self.safe_prompt_text = tk.Text(prompt_box, height=5, wrap="word")
        self.safe_prompt_text.pack(fill=BOTH)

    def connect_api(self) -> None:
        if genai is None:
            messagebox.showerror(
                "Отсутствует зависимость",
                "Не найден пакет google-genai.\nУстановите зависимости командой: pip install -r requirements.txt",
            )
            self.status_var.set("Ошибка: не установлен google-genai")
            return

        key = self.api_key_var.get().strip()
        if not key:
            messagebox.showwarning("API", "Введите GEMINI_API_KEY")
            return
        self.client = genai.Client(api_key=key)
        self.status_var.set("API подключен")

    def generate_cover(self) -> None:
        if self.client is None:
            self.connect_api()
            if self.client is None:
                return

        user_request = self.prompt_text.get("1.0", END).strip()
        if not user_request:
            messagebox.showwarning("Запрос", "Введите запрос")
            return

        self.generate_btn.config(state="disabled")
        self.status_var.set("Генерация...")
        threading.Thread(target=self._generate_cover_worker, args=(user_request,), daemon=True).start()

    def _generate_cover_worker(self, user_request: str) -> None:
        try:
            prompt_data = self._build_safe_prompt(user_request)
            self.root.after(0, lambda: self._set_safe_prompt(prompt_data.safe_prompt))

            image = self._generate_image(prompt_data.safe_prompt)
            ts_name = f"cover_{self._timestamp()}.png"
            path = OUTPUT_DIR / ts_name
            image.save(path)

            self.original_image = image
            self.edited_image = image.copy()
            self.latest_output_path = path

            self.root.after(0, self.refresh_preview)
            self.root.after(0, lambda: self.status_var.set(f"Готово: {path}"))
        except Exception as exc:
            self.root.after(0, lambda: messagebox.showerror("Ошибка", str(exc)))
            self.root.after(0, lambda: self.status_var.set("Ошибка"))
        finally:
            self.root.after(0, lambda: self.generate_btn.config(state="normal"))

    def _build_safe_prompt(self, user_request: str) -> GeneratedPrompt:
        system_instruction = (
            "Ты редактор промтов для модели генерации изображений. "
            "Твоя задача: создать безопасный, допустимый для политики prompt для обложки книги без текста на изображении. "
            "Сохраняй замысел пользователя, но смягчай потенциально запрещённые/рискованные детали. "
            "Если запрос содержит элементы, которые могут вызвать блокировку (реалистичное насилие, сексуальный контент, "
            "известные личности, логотипы, торговые марки, запрещённые темы), преобразуй сцену в нейтральную художественную "
            "интерпретацию без нарушения правил. "
            "Верни ответ в формате:\n"
            "SAFE_PROMPT: <одна подробная строка для генерации изображения>\n"
            "RATIONALE: <кратко, какие правки внесены для безопасности>"
        )

        response = self.client.models.generate_content(
            model=TEXT_MODEL,
            contents=[
                {"role": "user", "parts": [{"text": system_instruction}]},
                {
                    "role": "user",
                    "parts": [{"text": f"Исходный запрос пользователя: {user_request}"}],
                },
            ],
        )

        text = (response.text or "").strip()
        safe_prompt = ""
        rationale = ""
        for line in text.splitlines():
            if line.startswith("SAFE_PROMPT:"):
                safe_prompt = line.replace("SAFE_PROMPT:", "", 1).strip()
            if line.startswith("RATIONALE:"):
                rationale = line.replace("RATIONALE:", "", 1).strip()

        if not safe_prompt:
            safe_prompt = (
                "Book cover illustration, no text, cinematic composition, detailed art direction, "
                "clean safe visual content, dramatic lighting, high quality"
            )
            rationale = "Использован запасной безопасный промт."

        return GeneratedPrompt(safe_prompt=safe_prompt, rationale=rationale)

    def _generate_image(self, safe_prompt: str) -> Image.Image:
        response = self.client.models.generate_content(
            model=IMAGE_MODEL,
            contents=safe_prompt,
        )

        image_bytes = None
        for part in response.candidates[0].content.parts:
            inline_data = getattr(part, "inline_data", None)
            if inline_data and getattr(inline_data, "data", None):
                raw = inline_data.data
                if isinstance(raw, str):
                    image_bytes = base64.b64decode(raw)
                else:
                    image_bytes = raw
                break

        if not image_bytes:
            raise RuntimeError("Gemini не вернул изображение. Попробуйте переформулировать запрос.")

        return Image.open(io.BytesIO(image_bytes)).convert("RGBA")

    def _set_safe_prompt(self, prompt: str) -> None:
        self.safe_prompt_text.delete("1.0", END)
        self.safe_prompt_text.insert(END, prompt)

    def refresh_preview(self) -> None:
        if self.edited_image is None:
            return
        view = self.edited_image.copy()
        view.thumbnail((760, 560))
        self.preview_photo = ImageTk.PhotoImage(view)
        self.image_label.config(image=self.preview_photo)

    def apply_edits(self) -> None:
        if self.original_image is None:
            messagebox.showwarning("Нет изображения", "Сначала сгенерируйте обложку")
            return

        img = self.original_image.copy().convert("RGBA")
        draw = ImageDraw.Draw(img)
        width, height = img.size

        title = self.title_var.get().strip()
        note = self.note_var.get().strip()

        font_title = self._font(size=max(32, width // 18))
        font_note = self._font(size=max(20, width // 38))

        y = int(height * 0.78)
        if title:
            draw.rectangle([(0, y - 10), (width, y + 80)], fill=(0, 0, 0, 160))
            draw.text((30, y), title, font=font_title, fill=(255, 255, 255, 255))
            y += 70

        if note:
            draw.rectangle([(0, y - 4), (width, y + 40)], fill=(0, 0, 0, 120))
            draw.text((30, y), note, font=font_note, fill=(255, 230, 130, 255))

        badge_y = 20
        if self.badge_18_var.get():
            self._draw_badge(draw, (20, badge_y), "18+", (170, 20, 20, 220))
            badge_y += 58
        if self.badge_explicit_var.get():
            self._draw_badge(draw, (20, badge_y), "НЕЦЕНЗУРНО", (110, 40, 140, 220))

        self.edited_image = img
        self.refresh_preview()
        self.status_var.set("Правки применены")

    def save_image(self) -> None:
        if self.edited_image is None:
            messagebox.showwarning("Нет изображения", "Нечего сохранять")
            return

        default_name = f"cover_final_{self._timestamp()}.png"
        file_path = filedialog.asksaveasfilename(
            title="Сохранить обложку",
            defaultextension=".png",
            initialfile=default_name,
            filetypes=[("PNG", "*.png")],
        )
        if not file_path:
            return

        self.edited_image.save(file_path)
        self.status_var.set(f"Сохранено: {file_path}")

    @staticmethod
    def _font(size: int) -> ImageFont.ImageFont:
        try:
            return ImageFont.truetype("arial.ttf", size=size)
        except OSError:
            return ImageFont.load_default()

    @staticmethod
    def _draw_badge(draw: ImageDraw.ImageDraw, pos: tuple[int, int], text: str, color: tuple[int, int, int, int]) -> None:
        x, y = pos
        font = ImageFont.load_default()
        pad_x, pad_y = 12, 8
        bbox = draw.textbbox((x, y), text, font=font)
        w = (bbox[2] - bbox[0]) + pad_x * 2
        h = (bbox[3] - bbox[1]) + pad_y * 2
        draw.rounded_rectangle([(x, y), (x + w, y + h)], radius=10, fill=color)
        draw.text((x + pad_x, y + pad_y), text, fill=(255, 255, 255, 255), font=font)

    @staticmethod
    def _timestamp() -> str:
        from datetime import datetime

        return datetime.now().strftime("%Y%m%d_%H%M%S")


if __name__ == "__main__":
    root = tk.Tk()
    app = CoverGeneratorApp(root)
    root.mainloop()
