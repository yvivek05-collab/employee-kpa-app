"""Render progress curves and monthly values in one image for PDF and Word exports."""
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont


def progress_chart_image(curve, plan_series, current_index=None):
    width, left, right, top, bottom = 2200, 190, 2170, 20, 545
    table_top, row_height = bottom + 8, 36
    rows = [(name, values, ("#3068a8", "#d45f24", "#636363", "#8a5a9c", "#bc8f15")[index % 5])
            for index, (name, values) in enumerate(plan_series)]
    rows.append(("Actual", [point.get("actual") for point in curve], "#538440"))
    height = table_top + row_height * (len(rows) + 1) + 14
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 18)
        bold = ImageFont.truetype("DejaVuSans-Bold.ttf", 18)
    except OSError:
        font = bold = ImageFont.load_default()
    count = len(curve)
    if not count:
        out = BytesIO(); image.save(out, format="PNG"); out.seek(0); return out
    cell = (right - left) / count
    def center(i): return left + (i + .5) * cell
    def center_text(text, x, y, font=font, fill="#24364a"):
        box = draw.textbbox((0, 0), str(text), font=font)
        draw.text((x - (box[2] - box[0]) / 2, y - box[1]), str(text), font=font, fill=fill)
    # Percentage grid, aligned to the columns in the data table.
    for value in range(0, 111, 10):
        y = bottom - (bottom - top) * value / 110
        draw.line((left, y, right, y), fill="#adb7c0", width=1)
        center_text(f"{value}%", left - 35, y - 10)
    for i in range(count + 1):
        x = left + i * cell
        draw.line((x, top, x, bottom), fill="#bdc5cd", width=1)
    for _, values, color in rows:
        previous = None
        for i, value in enumerate(values):
            if value is None:
                previous = None
                continue
            x = center(i)
            y = bottom - (bottom - top) * max(0, min(float(value), 110)) / 110
            if previous:
                draw.line((*previous, x, y), fill=color, width=3)
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=color)
            previous = (x, y)
    # Month header and series values sit immediately below the chart.
    table_bottom = table_top + row_height * (len(rows) + 1)
    if current_index is not None and 0 <= current_index < count:
        x0 = left + current_index * cell
        draw.rectangle((x0, table_top, x0 + cell, table_bottom), fill="#fff5d6")
    for row in range(len(rows) + 2):
        y = table_top + row * row_height
        draw.line((0, y, right, y), fill="#8997a6", width=1)
    draw.line((0, table_top, 0, table_bottom), fill="#8997a6", width=1)
    for i in range(count + 1):
        x = left + i * cell
        draw.line((x, table_top, x, table_bottom), fill="#8997a6", width=1)
    for i, point in enumerate(curve):
        center_text(point.get("label", ""), center(i), table_top + 7, bold)
    for index, (name, values, color) in enumerate(rows):
        y = table_top + (index + 1) * row_height
        draw.line((12, y + row_height / 2, 39, y + row_height / 2), fill=color, width=3)
        label = name
        while label and draw.textbbox((0, 0), label, font=font)[2] > left - 54:
            label = label[:-1]
        if label != name:
            label = label.rstrip() + "…"
        draw.text((46, y + 8), label, font=font, fill="#24364a")
        for i, value in enumerate(values):
            if i < count:
                center_text(f"{float(value):.1f}%" if value is not None else "-", center(i), y + 8, font, color)
    out = BytesIO()
    image.save(out, format="PNG")
    out.seek(0)
    return out
