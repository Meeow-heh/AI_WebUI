import argparse
from PIL import Image
import os
from pathlib import Path

# Константы по умолчанию
DEFAULT_INPUT_DIR = "./png"
DEFAULT_OUTPUT_DIR = "./static/images/plants"
DEFAULT_DOWNSCALE = True
DEFAULT_MAX_WIDTH = 200
DEFAULT_MAX_HEIGHT = 240


def resize_image_with_aspect_ratio(image, max_width, max_height):
    """
    Изменяет размер изображения с сохранением соотношения сторон,
    чтобы оно помещалось внутрь прямоугольника max_width x max_height.

    Args:
        image (PIL.Image): Исходное изображение.
        max_width (int): Максимальная ширина.
        max_height (int): Максимальная высота.

    Returns:
        PIL.Image: Новое изображение с измененным размером.
    """
    original_width, original_height = image.size
    # Рассчитываем коэффициенты масштабирования по ширине и высоте
    width_ratio = max_width / original_width
    height_ratio = max_height / original_height
    # Выбираем минимальный коэффициент, чтобы изображение поместилось по обеим осям
    resize_ratio = min(width_ratio, height_ratio)

    new_width = int(original_width * resize_ratio)
    new_height = int(original_height * resize_ratio)

    # Используем LANCZOS для высококачественного ресемплирования
    resized_image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
    return resized_image


def convert_png_to_jpg(input_dir_path, output_dir_path, downscale=True, max_width=DEFAULT_MAX_WIDTH, max_height=DEFAULT_MAX_HEIGHT):
    """
    Конвертирует все PNG файлы из входной директории в JPG в выходную директорию.

    Args:
        input_dir_path (pathlib.Path): Путь к входной директории.
        output_dir_path (pathlib.Path): Путь к выходной директории.
        downscale (bool): Флаг, указывающий на необходимость изменения размера.
        max_width (int): Максимальная ширина для downsizing.
        max_height (int): Максимальная высота для downsizing.
    """
    # Создаем выходную директорию, если она не существует
    print(f"downscale = {downscale}, max_width = {max_width}, max_height = {max_height}")

    output_dir_path.mkdir(parents=True, exist_ok=True)

    # Находим все файлы *.png (регистронезависимо)
    png_files = list(input_dir_path.glob("*.png")) + list(input_dir_path.glob("*.PNG"))

    if not png_files:
        print(f"В директории {input_dir_path} не найдено файлов PNG.")
        return

    processed_count = 0
    for png_file in png_files:
        try:
            # Открываем изображение
            with Image.open(png_file) as img:
                # Преобразуем в RGB, если необходимо (JPG не поддерживает альфа-канал)
                if img.mode in ("RGBA", "LA", "P"):
                    rgb_img = img.convert("RGB")
                else:
                    rgb_img = img

                # Применяем downscale, если указан флаг
                final_img = resize_image_with_aspect_ratio(rgb_img, max_width, max_height) if downscale else rgb_img

                # Определяем имя выходного файла (заменяем .png на .jpg)
                output_file_path = output_dir_path / f"{png_file.stem}.jpg"

                # Сохраняем изображение в формате JPEG
                final_img.save(output_file_path, "JPEG", quality=95) # Можно настро print(f"Конвертирован: {png_file.name} -> {output_file_path.name}")
                processed_count += 1

        except Exception as e:
            print(f"Ошибка при обработке файла {png_file.name}: {e}")

    print(f"\nОбработка завершена. Обработано {processed_count} файлов.")


def main():
    parser = argparse.ArgumentParser(
        description="Конвертирует PNG файлы в JPG, с возможностью изменения размера."
    )
    parser.add_argument(
        "--input_dir",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help=f"Входная директория с PNG файлами. По умолчанию: '{DEFAULT_INPUT_DIR}'"
    )
    parser.add_argument(
        "--output_dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Выходная директория для JPG файлов. По умолчанию: '{DEFAULT_OUTPUT_DIR}'"
    )
    parser.add_argument(
        "--downscale",
        default=DEFAULT_DOWNSCALE,
        action='store_true',
        help="Флаг для изменения размера изображений с сохранением соотношения сторон."
    )
    parser.add_argument(
        "--max_width",
        type=int,
        default=DEFAULT_MAX_WIDTH,
        help=f"Максимальная ширина для downsizing (если включен --downscale). По умолчанию: {DEFAULT_MAX_WIDTH}"
    )
    parser.add_argument(
        "--max_height",
        type=int,
        default=DEFAULT_MAX_HEIGHT,
        help=f"Максимальная высота для downsizing (если включен --downscale). По умолчанию: {DEFAULT_MAX_HEIGHT}"
    )

    args = parser.parse_args()

    # Запускаем основную функцию конвертации
    convert_png_to_jpg(
        input_dir_path=args.input_dir,
        output_dir_path=args.output_dir,
        downscale=args.downscale,
        max_width=args.max_width,
        max_height=args.max_height
    )


if __name__ == "__main__":
    main()
