from __future__ import annotations

from typing import Any
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from html import escape
import os
from pathlib import Path

MPL_CONFIG_DIR = Path(__file__).resolve().parent.parent / "data" / ".matplotlib"
MPL_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MPL_CONFIG_DIR))
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from babel.dates import format_date
from babel.numbers import format_currency
from matplotlib.ticker import FuncFormatter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from services.reporting import CategoryAggregateRow, MonthlyAggregateRow, ReportDataBundle, ReportTransactionRow

LOCALE = "en_US"
MARGIN = 0.68 * inch
PAGE_WIDTH, PAGE_HEIGHT = LETTER
CONTENT_WIDTH = PAGE_WIDTH - (MARGIN * 2)
BODY_FONT = 10
SMALL_FONT = 9
OTHER_COLOR = "#94a3b8"
CATEGORY_PALETTE = [
    "#0f766e",
    "#2563eb",
    "#0891b2",
    "#16a34a",
    "#f59e0b",
    "#dc2626",
    "#7c3aed",
    "#ea580c",
    "#4f46e5",
    "#059669",
    "#b45309",
    "#be185d",
]


@dataclass(frozen=True)
class ConsolidatedCategory:
    category_name: str
    total_amount_cents: int
    tx_count: int
    percent_of_total: Decimal
    source_categories: tuple[CategoryAggregateRow, ...] = ()


def _currency_from_cents(cents: int, *, absolute: bool = False) -> str:
    amount = Decimal(abs(cents) if absolute else cents) / Decimal("100")
    return format_currency(amount, "USD", locale=LOCALE)


def _percent(value: Decimal) -> str:
    return f"{float(value) * 100:.1f}%"


def _blend_hex_color(hex_color: str, *, mix_with: str = "#ffffff", ratio: float = 0.18) -> colors.Color:
    def _parse(channel_text: str) -> int:
        return int(channel_text, 16)

    base = hex_color.lstrip("#")
    mix = mix_with.lstrip("#")
    base_rgb = tuple(_parse(base[index : index + 2]) for index in range(0, 6, 2))
    mix_rgb = tuple(_parse(mix[index : index + 2]) for index in range(0, 6, 2))
    blended = tuple(
        int(round((base_value * ratio) + (mix_value * (1 - ratio))))
        for base_value, mix_value in zip(base_rgb, mix_rgb, strict=True)
    )
    return colors.Color(*(component / 255 for component in blended))


def _build_color_map(bundle: ReportDataBundle) -> dict[str, str]:
    category_names = sorted(row.category_name for row in bundle.category_rows)
    mapping: dict[str, str] = {}
    for index, name in enumerate(category_names):
        mapping[name] = CATEGORY_PALETTE[index % len(CATEGORY_PALETTE)]
    mapping["Other"] = OTHER_COLOR
    return mapping


def _consolidate_categories(
    rows: tuple[CategoryAggregateRow, ...],
    *,
    total_amount_cents: int,
    max_slices: int = 8,
    percent_threshold: Decimal = Decimal("0.03"),
) -> tuple[ConsolidatedCategory, ...]:
    if not rows:
        return ()

    should_consolidate = len(rows) > max_slices or any(
        row.percent_of_total < percent_threshold for row in rows
    )
    if not should_consolidate:
        return tuple(
            ConsolidatedCategory(
                category_name=row.category_name,
                total_amount_cents=row.total_amount_cents,
                tx_count=row.tx_count,
                percent_of_total=row.percent_of_total,
            )
            for row in rows
        )

    kept: list[ConsolidatedCategory] = []
    other_members: list[CategoryAggregateRow] = []
    for index, row in enumerate(rows):
        if len(kept) >= max_slices - 1:
            other_members.extend(rows[index:])
            break
        if kept and row.percent_of_total < percent_threshold:
            other_members.extend(rows[index:])
            break
        kept.append(
            ConsolidatedCategory(
                category_name=row.category_name,
                total_amount_cents=row.total_amount_cents,
                tx_count=row.tx_count,
                percent_of_total=row.percent_of_total,
            )
        )

    if not kept and rows:
        kept.append(
            ConsolidatedCategory(
                category_name=rows[0].category_name,
                total_amount_cents=rows[0].total_amount_cents,
                tx_count=rows[0].tx_count,
                percent_of_total=rows[0].percent_of_total,
            )
        )
        other_members = list(rows[1:])

    if other_members:
        other_total = sum(row.total_amount_cents for row in other_members)
        kept.append(
            ConsolidatedCategory(
                category_name="Other",
                total_amount_cents=other_total,
                tx_count=sum(row.tx_count for row in other_members),
                percent_of_total=Decimal(other_total) / Decimal(total_amount_cents or 1)
                if total_amount_cents
                else Decimal("0"),
                source_categories=tuple(other_members),
            )
        )
    return tuple(kept)


def _select_monthly_chart_series(
    bundle: ReportDataBundle,
    *,
    max_series: int = 8,
) -> tuple[ConsolidatedCategory, ...]:
    if len(bundle.category_rows) <= max_series:
        return tuple(
            ConsolidatedCategory(
                category_name=row.category_name,
                total_amount_cents=row.total_amount_cents,
                tx_count=row.tx_count,
                percent_of_total=row.percent_of_total,
            )
            for row in bundle.category_rows
        )

    head = list(bundle.category_rows[: max_series - 1])
    tail = list(bundle.category_rows[max_series - 1 :])
    total_amount_cents = bundle.metrics.total_amount_cents
    return tuple(
        [
            *(
                ConsolidatedCategory(
                    category_name=row.category_name,
                    total_amount_cents=row.total_amount_cents,
                    tx_count=row.tx_count,
                    percent_of_total=row.percent_of_total,
                )
                for row in head
            ),
            ConsolidatedCategory(
                category_name="Other",
                total_amount_cents=sum(row.total_amount_cents for row in tail),
                tx_count=sum(row.tx_count for row in tail),
                percent_of_total=Decimal(
                    sum(row.total_amount_cents for row in tail)
                )
                / Decimal(total_amount_cents or 1)
                if total_amount_cents
                else Decimal("0"),
                source_categories=tuple(tail),
            ),
        ]
    )


def _build_monthly_series_map(
    monthly_rows: tuple[MonthlyAggregateRow, ...],
    *,
    month_labels: tuple[str, ...],
    series: tuple[ConsolidatedCategory, ...],
) -> dict[str, list[int]]:
    by_month_category = {
        (row.month, row.category_name): row.total_amount_cents
        for row in monthly_rows
    }
    series_names = [row.category_name for row in series]
    data = {name: [0 for _ in month_labels] for name in series_names}

    other_sources: set[str] = set()
    for row in series:
        if row.category_name == "Other":
            other_sources = {member.category_name for member in row.source_categories}

    for month_index, month in enumerate(month_labels):
        for row in series:
            if row.category_name == "Other":
                data["Other"][month_index] = sum(
                    by_month_category.get((month, source_name), 0)
                    for source_name in other_sources
                )
            else:
                data[row.category_name][month_index] = by_month_category.get(
                    (month, row.category_name),
                    0,
                )
    return data


def _render_category_pie(
    rows: tuple[ConsolidatedCategory, ...],
    *,
    color_map: dict[str, str],
) -> bytes:
    figure, axis = plt.subplots(figsize=(5.6, 4.2), dpi=170)
    figure.patch.set_facecolor("#ffffff")
    if not rows or sum(row.total_amount_cents for row in rows) <= 0:
        axis.text(
            0.5,
            0.5,
            "No category activity\nin scope",
            ha="center",
            va="center",
            fontsize=12,
            color="#334155",
        )
        axis.axis("off")
    else:
        values = [row.total_amount_cents / 100 for row in rows]
        colors_used = [color_map.get(row.category_name, OTHER_COLOR) for row in rows]
        wedges, _ = axis.pie(
            values,
            startangle=90,
            counterclock=False,
            colors=colors_used,
            wedgeprops={"linewidth": 1, "edgecolor": "white"},
            radius=0.92,
        )
        axis.set_aspect("equal", adjustable="box")
        figure.subplots_adjust(left=0.03, right=0.97, top=0.97, bottom=0.03)

        callouts: list[tuple[float, float, str, float, float]] = []
        for wedge, row in zip(wedges, rows):
            angle = np.deg2rad((wedge.theta1 + wedge.theta2) / 2)
            x = float(np.cos(angle))
            y = float(np.sin(angle))
            callouts.append(
                (
                    x,
                    y,
                    f"{row.category_name} {_percent(row.percent_of_total)}",
                    0.92 * x,
                    0.92 * y,
                )
            )

        label_font_size = 8 if len(rows) > 5 else 9
        min_gap = 0.18 if len(rows) <= 4 else 0.14
        label_radius_x = 1.42
        label_limit_y = 1.10

        for side in (-1, 1):
            side_items = [item for item in callouts if item[0] * side >= 0]
            side_items.sort(key=lambda item: item[1], reverse=True)
            adjusted: list[tuple[float, float, str, float, float]] = []
            last_y = label_limit_y + min_gap
            for item in side_items:
                target_y = min(item[1] * 1.15, label_limit_y)
                if target_y > last_y - min_gap:
                    target_y = last_y - min_gap
                adjusted.append((item[0], target_y, item[2], item[3], item[4]))
                last_y = target_y

            if adjusted:
                overflow = adjusted[-1][1] + label_limit_y
                if overflow < 0:
                    shift = min(-overflow, label_limit_y - adjusted[0][1])
                    adjusted = [
                        (item[0], item[1] + shift, item[2], item[3], item[4])
                        for item in adjusted
                    ]

            for x, target_y, label, anchor_x, anchor_y in adjusted:
                label_x = label_radius_x if x >= 0 else -label_radius_x
                axis.annotate(
                    label,
                    xy=(anchor_x, anchor_y),
                    xytext=(label_x, target_y),
                    ha="left" if x >= 0 else "right",
                    va="center",
                    fontsize=label_font_size,
                    color="#0f172a",
                    arrowprops={
                        "arrowstyle": "-",
                        "color": "#64748b",
                        "lw": 1.0,
                        "shrinkA": 0,
                        "shrinkB": 0,
                    },
                )
        axis.axis("off")

    output = BytesIO()
    figure.savefig(output, format="png", bbox_inches="tight", metadata={})
    plt.close(figure)
    return output.getvalue()


def _render_monthly_chart(
    bundle: ReportDataBundle,
    *,
    series: tuple[ConsolidatedCategory, ...],
    color_map: dict[str, str],
) -> bytes:
    figure, axis = plt.subplots(figsize=(8.6, 3.5), dpi=170)
    figure.patch.set_facecolor("#ffffff")
    axis.set_facecolor("#ffffff")

    if not bundle.month_labels or not series:
        axis.text(
            0.5,
            0.5,
            "No monthly activity\nin scope",
            ha="center",
            va="center",
            fontsize=12,
            color="#334155",
        )
        axis.axis("off")
    else:
        positions = np.arange(len(bundle.month_labels))
        bottom = np.zeros(len(bundle.month_labels))
        series_map = _build_monthly_series_map(
            bundle.monthly_rows,
            month_labels=bundle.month_labels,
            series=series,
        )
        for row in series:
            values = np.array(series_map[row.category_name], dtype=float) / 100
            axis.bar(
                positions,
                values,
                bottom=bottom,
                width=0.7,
                color=color_map.get(row.category_name, OTHER_COLOR),
                label=row.category_name,
                edgecolor="white",
                linewidth=0.3,
            )
            bottom = bottom + values

        axis.set_xlim(-0.55, len(bundle.month_labels) - 0.45)
        axis.set_xticks(positions)
        axis.set_xticklabels(
            [
                format_date(date.fromisoformat(f"{month}-01"), format="MMM yy", locale=LOCALE)
                for month in bundle.month_labels
            ],
            rotation=35,
            ha="right",
            fontsize=8,
        )
        axis.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: format_currency(value, "USD", locale=LOCALE))
        )
        axis.tick_params(axis="y", labelsize=8)
        axis.grid(axis="y", alpha=0.22, linewidth=0.6)
        axis.set_axisbelow(True)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.margins(x=0.02)

    output = BytesIO()
    figure.tight_layout()
    figure.savefig(output, format="png", bbox_inches="tight", metadata={})
    plt.close(figure)
    return output.getvalue()


def _render_single_series_monthly_chart(
    bundle: ReportDataBundle,
    *,
    color: str,
) -> bytes:
    figure, axis = plt.subplots(figsize=(8.6, 3.5), dpi=170)
    figure.patch.set_facecolor("#ffffff")
    axis.set_facecolor("#ffffff")

    if not bundle.month_labels:
        axis.text(
            0.5,
            0.5,
            "No monthly activity\nin scope",
            ha="center",
            va="center",
            fontsize=12,
            color="#334155",
        )
        axis.axis("off")
    else:
        month_totals = {month: 0 for month in bundle.month_labels}
        for row in bundle.monthly_rows:
            month_totals[row.month] = month_totals.get(row.month, 0) + row.total_amount_cents

        positions = np.arange(len(bundle.month_labels))
        values = np.array([month_totals.get(month, 0) for month in bundle.month_labels], dtype=float) / 100
        axis.bar(
            positions,
            values,
            width=0.62,
            color=color,
            edgecolor="white",
            linewidth=0.3,
        )
        max_value = float(values.max()) if len(values) else 0.0
        headroom = max(28.0, max_value * 0.34) if max_value > 0 else 18.0
        axis.set_ylim(0, max_value + headroom)
        axis.set_xlim(-0.55, len(bundle.month_labels) - 0.05)
        axis.set_xticks(positions)
        axis.set_xticklabels(
            [
                format_date(date.fromisoformat(f"{month}-01"), format="MMM yy", locale=LOCALE)
                for month in bundle.month_labels
            ],
            rotation=35,
            ha="right",
            fontsize=8,
        )
        axis.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: format_currency(value, "USD", locale=LOCALE))
        )
        axis.tick_params(axis="y", labelsize=8)
        axis.grid(axis="y", alpha=0.22, linewidth=0.6)
        axis.set_axisbelow(True)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.margins(x=0.02)

        if max_value > 0:
            vertical_base_y = max_value + (headroom * 0.10)
            tier_step = headroom * 0.12
            diagonal_dx = 0.22
            diagonal_dy = headroom * 0.12
            for index, (x_value, month_total) in enumerate(zip(positions, values, strict=True)):
                if month_total <= 0:
                    continue

                tier = index % 2
                line_top_y = vertical_base_y + (tier * tier_step)
                text_x = float(x_value) + diagonal_dx
                text_y = line_top_y + diagonal_dy

                axis.plot(
                    [float(x_value), float(x_value)],
                    [float(month_total), line_top_y],
                    color="#1f2937",
                    linewidth=0.9,
                    clip_on=False,
                )
                axis.plot(
                    [float(x_value), text_x],
                    [line_top_y, text_y],
                    color="#1f2937",
                    linewidth=0.9,
                    clip_on=False,
                )
                axis.text(
                    text_x,
                    text_y,
                    format_currency(month_total, "USD", locale=LOCALE),
                    rotation=45,
                    rotation_mode="anchor",
                    ha="left",
                    va="bottom",
                    fontsize=8,
                    fontweight="medium",
                    color="#0f172a",
                    clip_on=False,
                )

    output = BytesIO()
    figure.tight_layout()
    figure.savefig(output, format="png", bbox_inches="tight", metadata={})
    plt.close(figure)
    return output.getvalue()


def _build_styles() -> dict[str, ParagraphStyle]:
    sample = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=sample["Title"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=colors.HexColor("#0f172a"),
            alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=10.5,
            leading=13,
            textColor=colors.HexColor("#475569"),
        ),
        "body": ParagraphStyle(
            "ReportBody",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=10,
            leading=12.5,
            textColor=colors.HexColor("#0f172a"),
        ),
        "small": ParagraphStyle(
            "ReportSmall",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=11,
            textColor=colors.HexColor("#334155"),
        ),
        "label": ParagraphStyle(
            "ReportLabel",
            parent=sample["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=10,
            textColor=colors.HexColor("#475569"),
        ),
        "right_small": ParagraphStyle(
            "ReportRightSmall",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=11,
            textColor=colors.HexColor("#334155"),
            alignment=TA_RIGHT,
        ),
    }


def _draw_paragraph(
    pdf: canvas.Canvas,
    text: str,
    style: ParagraphStyle,
    x: float,
    y_top: float,
    width: float,
) -> float:
    paragraph = Paragraph(text, style)
    wrapped_width, wrapped_height = paragraph.wrap(width, PAGE_HEIGHT)
    paragraph.drawOn(pdf, x, y_top - wrapped_height)
    return wrapped_height


def _draw_metric_summary(
    pdf: canvas.Canvas,
    bundle: ReportDataBundle,
    *,
    x: float,
    y_top: float,
) -> float:
    metrics = [
        ("Total Amount", _currency_from_cents(bundle.metrics.total_amount_cents, absolute=True)),
        ("Transactions", str(bundle.metrics.transaction_count)),
        ("Unique Merchants", str(bundle.metrics.unique_merchant_count)),
    ]
    label_font = ("Helvetica-Bold", 8)
    value_font = ("Helvetica", 9)
    divider_color = colors.HexColor("#cbd5e1")
    text_color = colors.HexColor("#0f172a")
    baseline_y = y_top - 10
    current_x = x

    for index, (label, value) in enumerate(metrics):
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.setFont(*label_font)
        pdf.drawString(current_x, baseline_y, label)
        current_x += stringWidth(label, *label_font) + 6

        pdf.setFillColor(text_color)
        pdf.setFont(*value_font)
        pdf.drawString(current_x, baseline_y, value)
        current_x += stringWidth(value, *value_font)

        if index < len(metrics) - 1:
            current_x += 10
            pdf.setStrokeColor(divider_color)
            pdf.setLineWidth(0.8)
            pdf.line(current_x, baseline_y - 4, current_x, baseline_y + 6)
            current_x += 10

    return 18


def _build_other_notes_text(
    row: ConsolidatedCategory | None,
    *,
    max_width: float,
    font_name: str = "Helvetica",
    font_size: float = 7.5,
    max_lines: int = 2,
) -> str:
    if row is None or not row.source_categories:
        return ""

    items = [
        f"{source.category_name} ({_currency_from_cents(source.total_amount_cents, absolute=True)})"
        for source in row.source_categories
    ]
    prefix = "Pie Other includes: "
    full_text = prefix + ", ".join(items)
    if len(simpleSplit(full_text, font_name, font_size, max_width)) <= max_lines:
        return full_text

    for visible_count in range(len(items) - 1, 0, -1):
        remaining = len(items) - visible_count
        candidate = (
            prefix
            + ", ".join(items[:visible_count])
            + f", + {remaining} more; see Appendix"
        )
        if len(simpleSplit(candidate, font_name, font_size, max_width)) <= max_lines:
            return candidate

    fallback = f"Pie Other includes: {items[0]}"
    if len(items) > 1:
        fallback += f", + {len(items) - 1} more; see Appendix"
    if len(simpleSplit(fallback, font_name, font_size, max_width)) <= max_lines:
        return fallback
    return "See Appendix for consolidated category details."


def _shared_category_table(
    bundle: ReportDataBundle,
    *,
    pie_rows: tuple[ConsolidatedCategory, ...],
    monthly_series: tuple[ConsolidatedCategory, ...],
    color_map: dict[str, str],
    width: float,
) -> tuple[Table | None, str | None]:
    displayed_names = {
        row.category_name
        for row in (*pie_rows, *monthly_series)
        if row.category_name != "Other"
    }
    full_by_name = {row.category_name: row for row in bundle.category_rows}
    ordered_rows: list[ConsolidatedCategory] = []
    for row in bundle.category_rows:
        if row.category_name in displayed_names:
            ordered_rows.append(
                ConsolidatedCategory(
                    category_name=row.category_name,
                    total_amount_cents=row.total_amount_cents,
                    tx_count=row.tx_count,
                    percent_of_total=row.percent_of_total,
                )
            )

    other_row = next((row for row in pie_rows if row.category_name == "Other"), None)
    if other_row is None:
        other_row = next((row for row in monthly_series if row.category_name == "Other"), None)
    if other_row is not None:
        ordered_rows.append(other_row)

    if not ordered_rows:
        return None, None

    category_style = ParagraphStyle(
        "SharedLegendCategory",
        fontName="Helvetica",
        fontSize=7,
        leading=8.2,
        textColor=colors.HexColor("#0f172a"),
    )
    amount_style = ParagraphStyle(
        "SharedLegendAmount",
        fontName="Helvetica",
        fontSize=7,
        leading=8.2,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
    )
    percent_style = ParagraphStyle(
        "SharedLegendPercent",
        fontName="Helvetica",
        fontSize=7,
        leading=8.2,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
    )
    count_style = ParagraphStyle(
        "SharedLegendCount",
        fontName="Helvetica",
        fontSize=7,
        leading=8.2,
        textColor=colors.HexColor("#0f172a"),
        alignment=TA_CENTER,
    )
    data = [["Category", "Total", "%", "Count"]]
    for row in ordered_rows:
        full_row = full_by_name.get(row.category_name)
        if row.category_name == "Other" or full_row is None:
            total_amount_cents = row.total_amount_cents
            tx_count = row.tx_count
            percent_of_total = row.percent_of_total
        else:
            total_amount_cents = full_row.total_amount_cents
            tx_count = full_row.tx_count
            percent_of_total = full_row.percent_of_total
        swatch = (
            f'<font color="{color_map.get(row.category_name, OTHER_COLOR)}">&#9632;</font> '
            f"{escape(row.category_name)}"
        )
        data.append(
            [
                Paragraph(swatch, category_style),
                Paragraph(
                    _currency_from_cents(total_amount_cents, absolute=True),
                    amount_style,
                ),
                Paragraph(_percent(percent_of_total), percent_style),
                Paragraph(str(tx_count), count_style),
            ]
        )

    table = Table(
        data,
        colWidths=[max(width - 104, 50), 44, 32, 28],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 7),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.55, colors.HexColor("#cbd5e1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (2, 0), (3, -1), 1.5),
                ("RIGHTPADDING", (2, 0), (3, -1), 1.5),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return table, _build_other_notes_text(other_row, max_width=width, font_size=7.2)


def _build_transactions_table(rows: list[ReportTransactionRow], *, font_size: int) -> Table:
    data = [["Date", "Merchant", "Account", "Category", "Amount"]]
    for row in rows:
        data.append(
            [
                row.transaction_date.isoformat(),
                row.merchant,
                row.account,
                row.category_name,
                _currency_from_cents(row.amount_cents),
            ]
        )

    table = Table(
        data,
        colWidths=[62, 150, 96, 104, 72],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), font_size),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), font_size),
                ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _fit_table_rows(
    rows: list[ReportTransactionRow],
    *,
    available_height: float,
    font_size: int,
) -> tuple[Table | None, int]:
    if not rows:
        return None, 0

    for count in range(len(rows), 0, -1):
        table = _build_transactions_table(rows[:count], font_size=font_size)
        _, height = table.wrap(CONTENT_WIDTH, available_height)
        if height <= available_height:
            return table, count
    return None, 0


def _draw_footer(
    pdf: canvas.Canvas,
    *,
    page_number: int,
    notes_preview: str | None,
) -> None:
    footer_y = MARGIN - 20
    pdf.setStrokeColor(colors.HexColor("#cbd5e1"))
    pdf.line(MARGIN, footer_y + 16, PAGE_WIDTH - MARGIN, footer_y + 16)
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.drawString(MARGIN, footer_y, f"Page {page_number}")
    if notes_preview:
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawRightString(PAGE_WIDTH - MARGIN, footer_y, notes_preview)


def _notes_footer_text(notes: str | None) -> tuple[str | None, bool]:
    if not notes:
        return None, False
    lines = simpleSplit(notes, "Helvetica", 8.5, CONTENT_WIDTH * 0.52)
    if len(lines) <= 2:
        return "Notes: " + " ".join(lines), False
    return "Notes continue in appendix.", True


def _draw_appendix_notes(
    pdf: canvas.Canvas,
    *,
    notes: str,
    styles: dict[str, ParagraphStyle],
    page_number: int,
) -> None:
    pdf.showPage()
    _draw_page_background(pdf)
    y_top = PAGE_HEIGHT - MARGIN
    _draw_paragraph(pdf, "Appendix: Notes", styles["title"], MARGIN, y_top, CONTENT_WIDTH)
    note_height = _draw_paragraph(
        pdf,
        escape(notes).replace("\n", "<br/>"),
        styles["body"],
        MARGIN,
        y_top - 34,
        CONTENT_WIDTH,
    )
    del note_height
    _draw_footer(pdf, page_number=page_number, notes_preview=None)


def _draw_page_background(pdf: canvas.Canvas) -> None:
    pdf.setFillColor(colors.white)
    pdf.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)


def _draw_category_breakdown_appendix(
    pdf: canvas.Canvas,
    *,
    rows: tuple[CategoryAggregateRow, ...],
    styles: dict[str, ParagraphStyle],
    start_page_number: int,
) -> int:
    page_number = start_page_number
    data = [["Category", "Total", "%", "Count"]]
    for row in rows:
        data.append(
            [
                row.category_name,
                _currency_from_cents(row.total_amount_cents, absolute=True),
                _percent(row.percent_of_total),
                str(row.tx_count),
            ]
        )

    index = 1
    while index < len(data):
        pdf.showPage()
        _draw_page_background(pdf)
        page_number += 1
        _draw_paragraph(pdf, "Appendix: Category Breakdown (Full)", styles["title"], MARGIN, PAGE_HEIGHT - MARGIN, CONTENT_WIDTH)

        chunk_rows = [data[0]]
        while index < len(data):
            candidate = chunk_rows + [data[index]]
            table = Table(candidate, colWidths=[260, 96, 60, 60], repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 9),
                        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            _, height = table.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
            if height > PAGE_HEIGHT - (MARGIN * 2) - 32:
                break
            chunk_rows = candidate
            index += 1

        table = Table(chunk_rows, colWidths=[260, 96, 60, 60], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        _, height = table.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
        table.drawOn(pdf, MARGIN, PAGE_HEIGHT - MARGIN - 34 - height)
        _draw_footer(pdf, page_number=page_number, notes_preview=None)
    return page_number


def _draw_monthly_tax_breakdown_appendix(
    pdf: canvas.Canvas,
    *,
    bundle: ReportDataBundle,
    color_map: dict[str, str],
    styles: dict[str, ParagraphStyle],
    start_page_number: int,
) -> int:
    page_number = start_page_number
    category_names = [row.category_name for row in bundle.category_rows]
    if not bundle.month_labels:
        return page_number

    month_totals = {month: 0 for month in bundle.month_labels}
    month_category_totals = {
        month: {category_name: 0 for category_name in category_names}
        for month in bundle.month_labels
    }
    for row in bundle.monthly_rows:
        month_totals[row.month] = month_totals.get(row.month, 0) + row.total_amount_cents
        if row.month in month_category_totals:
            month_category_totals[row.month][row.category_name] = row.total_amount_cents

    header_style = ParagraphStyle(
        "MonthlyBreakdownHeader",
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=8,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0f172a"),
    )
    month_style = ParagraphStyle(
        "MonthlyBreakdownMonth",
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=8.5,
        textColor=colors.HexColor("#0f172a"),
    )
    total_style = ParagraphStyle(
        "MonthlyBreakdownTotal",
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=8,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0f172a"),
    )
    cell_style = ParagraphStyle(
        "MonthlyBreakdownCell",
        fontName="Helvetica",
        fontSize=6.7,
        leading=7.7,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0f172a"),
    )

    data: list[list[Any]] = [
        [
            Paragraph("Month", header_style),
            Paragraph("Grand Total", header_style),
            *[Paragraph(escape(category_name), header_style) for category_name in category_names],
        ]
    ]
    for month in bundle.month_labels:
        month_total = month_totals.get(month, 0)
        row_cells: list[Any] = [
            Paragraph(
                format_date(date.fromisoformat(f"{month}-01"), format="MMM yy", locale=LOCALE),
                month_style,
            ),
            Paragraph(
                _currency_from_cents(month_total, absolute=True),
                total_style,
            ),
        ]
        for category_name in category_names:
            category_total = month_category_totals[month][category_name]
            percent = (
                Decimal(category_total) / Decimal(month_total)
                if month_total
                else Decimal("0")
            )
            row_cells.append(
                Paragraph(
                    f"{escape(_currency_from_cents(category_total, absolute=True))}<br/>{escape(_percent(percent))}",
                    cell_style,
                )
            )
        data.append(row_cells)

    col_widths = [48, 60]
    remaining_width = CONTENT_WIDTH - sum(col_widths)
    category_width = remaining_width / max(len(category_names), 1)
    col_widths.extend([category_width for _ in category_names])
    table = Table(data, colWidths=col_widths, repeatRows=1)

    style_commands: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#e2e8f0")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("ROWBACKGROUNDS", (0, 1), (1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]
    for index, category_name in enumerate(category_names, start=2):
        tint = _blend_hex_color(color_map.get(category_name, OTHER_COLOR), ratio=0.16)
        tint_alt = _blend_hex_color(color_map.get(category_name, OTHER_COLOR), ratio=0.11)
        style_commands.extend(
            [
                ("BACKGROUND", (index, 0), (index, 0), tint),
                ("BACKGROUND", (index, 1), (index, -1), tint_alt),
            ]
        )

    table.setStyle(TableStyle(style_commands))

    pdf.showPage()
    _draw_page_background(pdf)
    page_number += 1
    _draw_paragraph(
        pdf,
        "Appendix: Monthly Category Breakdown",
        styles["title"],
        MARGIN,
        PAGE_HEIGHT - MARGIN,
        CONTENT_WIDTH,
    )
    subtitle = (
        "Each month shows the grand total, plus each category's monthly total and share of that month's expenses."
    )
    _draw_paragraph(
        pdf,
        subtitle,
        styles["small"],
        MARGIN,
        PAGE_HEIGHT - MARGIN - 30,
        CONTENT_WIDTH,
    )
    _, height = table.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
    table.drawOn(pdf, MARGIN, PAGE_HEIGHT - MARGIN - 54 - height)
    _draw_footer(pdf, page_number=page_number, notes_preview=None)
    return page_number


def _draw_transactions_appendix(
    pdf: canvas.Canvas,
    *,
    rows: tuple[ReportTransactionRow, ...],
    styles: dict[str, ParagraphStyle],
    start_page_number: int,
    font_size: int = 8,
) -> int:
    page_number = start_page_number
    index = 0
    rows_list = list(rows)

    if not rows_list:
        pdf.showPage()
        _draw_page_background(pdf)
        page_number += 1
        _draw_paragraph(pdf, "Transactions", styles["title"], MARGIN, PAGE_HEIGHT - MARGIN, CONTENT_WIDTH)
        pdf.setFont("Helvetica", 10)
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(MARGIN, PAGE_HEIGHT - MARGIN - 52, "No transactions matched the selected scope.")
        _draw_footer(pdf, page_number=page_number, notes_preview=None)
        return page_number

    while index < len(rows_list):
        pdf.showPage()
        _draw_page_background(pdf)
        page_number += 1
        _draw_paragraph(pdf, "Transactions", styles["title"], MARGIN, PAGE_HEIGHT - MARGIN, CONTENT_WIDTH)

        candidate_count = 1
        fitting_count = 0
        fitting_table: Table | None = None
        while index + candidate_count <= len(rows_list):
            table = _build_transactions_table(
                rows_list[index : index + candidate_count],
                font_size=font_size,
            )
            _, height = table.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
            if height > PAGE_HEIGHT - (MARGIN * 2) - 34:
                break
            fitting_table = table
            fitting_count = candidate_count
            candidate_count += 1

        if fitting_table is None or fitting_count == 0:
            fitting_table = _build_transactions_table(
                rows_list[index : index + 1],
                font_size=font_size,
            )
            fitting_count = 1

        _, height = fitting_table.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
        fitting_table.drawOn(pdf, MARGIN, PAGE_HEIGHT - MARGIN - 34 - height)
        _draw_footer(pdf, page_number=page_number, notes_preview=None)
        index += fitting_count

    return page_number


def _draw_report_family_header(
    pdf: canvas.Canvas,
    *,
    bundle: ReportDataBundle,
    styles: dict[str, ParagraphStyle],
) -> float:
    y_top = PAGE_HEIGHT - MARGIN
    header_title_style = ParagraphStyle(
        "HeaderTitle",
        parent=styles["title"],
        fontSize=30,
        leading=32,
        fontName="Helvetica-Bold",
    )
    header_subtitle_style = ParagraphStyle(
        "HeaderSubtitle",
        parent=styles["subtitle"],
        fontSize=17,
        leading=20,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#0f172a"),
    )
    header_meta_style = ParagraphStyle(
        "HeaderMeta",
        parent=styles["body"],
        fontSize=10,
        leading=13,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#0f172a"),
    )
    header_meta_center_style = ParagraphStyle(
        "HeaderMetaCenter",
        parent=header_meta_style,
        alignment=TA_CENTER,
    )
    header_meta_right_style = ParagraphStyle(
        "HeaderMetaRight",
        parent=header_meta_style,
        alignment=TA_RIGHT,
    )
    header_notes_style = ParagraphStyle(
        "HeaderNotes",
        parent=styles["body"],
        fontSize=11,
        leading=15,
        fontName="Helvetica",
        textColor=colors.HexColor("#0f172a"),
    )

    title_height = _draw_paragraph(
        pdf,
        escape(bundle.request.title),
        header_title_style,
        MARGIN,
        y_top,
        CONTENT_WIDTH,
    )
    current_y = y_top - title_height
    if bundle.request.subtitle:
        subtitle_height = _draw_paragraph(
            pdf,
            escape(bundle.request.subtitle),
            header_subtitle_style,
            MARGIN,
            current_y - 4,
            CONTENT_WIDTH,
        )
        current_y -= subtitle_height + 4

    meta_top = current_y - 6
    date_width = CONTENT_WIDTH * 0.44
    transactions_width = CONTENT_WIDTH * 0.22
    merchants_width = CONTENT_WIDTH - date_width - transactions_width
    meta_heights = [
        _draw_paragraph(
            pdf,
            (
                f"{escape(format_date(bundle.request.effective_start, format='long', locale=LOCALE))}"
                f" - {escape(format_date(bundle.request.effective_end, format='long', locale=LOCALE))}"
            ),
            header_meta_style,
            MARGIN,
            meta_top,
            date_width,
        ),
        _draw_paragraph(
            pdf,
            f"Transactions: {bundle.metrics.transaction_count}",
            header_meta_center_style,
            MARGIN + date_width,
            meta_top,
            transactions_width,
        ),
        _draw_paragraph(
            pdf,
            f"Unique Merchants: {bundle.metrics.unique_merchant_count}",
            header_meta_right_style,
            MARGIN + date_width + transactions_width,
            meta_top,
            merchants_width,
        ),
    ]
    current_y = meta_top - max(meta_heights)

    if bundle.request.notes:
        notes_height = _draw_paragraph(
            pdf,
            escape(bundle.request.notes).replace("\n", "<br/>"),
            header_notes_style,
            MARGIN,
            current_y - 10,
            CONTENT_WIDTH,
        )
        current_y -= notes_height + 10

    divider_y = current_y - 16
    pdf.setStrokeColor(colors.HexColor("#0f172a"))
    pdf.setLineWidth(0.8)
    pdf.line(MARGIN + 16, divider_y, PAGE_WIDTH - MARGIN - 16, divider_y)

    total_box_width = 160
    total_box_height = 58
    total_box_x = (PAGE_WIDTH - total_box_width) / 2
    total_box_y = divider_y - 18 - total_box_height
    pdf.setLineWidth(1.2)
    pdf.roundRect(total_box_x, total_box_y, total_box_width, total_box_height, 3, stroke=1, fill=0)
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawCentredString(PAGE_WIDTH / 2, total_box_y + total_box_height - 17, "Total")
    pdf.setFont("Helvetica", 22)
    pdf.drawCentredString(
        PAGE_WIDTH / 2,
        total_box_y + 16,
        _currency_from_cents(bundle.metrics.total_amount_cents, absolute=True),
    )
    return total_box_y - 18


def _render_internet_summary_pdf(bundle: ReportDataBundle) -> bytes:
    styles = _build_styles()
    color_map = _build_color_map(bundle)
    primary_category_name = bundle.category_rows[0].category_name if bundle.category_rows else "Internet service"
    monthly_image = _render_single_series_monthly_chart(
        bundle,
        color=color_map.get(primary_category_name, CATEGORY_PALETTE[0]),
    )

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=LETTER, invariant=1, pageCompression=1)
    pdf.setTitle(bundle.request.title)
    pdf.setAuthor("Gowrox Finance")
    pdf.setSubject(bundle.request.definition.label)
    pdf.setCreator("Gowrox Finance Reports")

    _draw_page_background(pdf)
    page_number = 1
    y_top = _draw_report_family_header(pdf, bundle=bundle, styles=styles)

    pdf.setFont("Helvetica-Bold", 12)
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.drawString(MARGIN, y_top, "Monthly Internet Expense Trend")

    chart_top = y_top - 10
    chart_height = 230
    pdf.drawImage(
        ImageReader(BytesIO(monthly_image)),
        MARGIN,
        chart_top - chart_height,
        width=CONTENT_WIDTH,
        height=chart_height,
        preserveAspectRatio=True,
        mask="auto",
    )

    _draw_footer(pdf, page_number=page_number, notes_preview=None)
    page_number = _draw_transactions_appendix(
        pdf,
        rows=bundle.transactions,
        styles=styles,
        start_page_number=page_number,
        font_size=9,
    )

    pdf.save()
    return output.getvalue()


def render_report_pdf(bundle: ReportDataBundle) -> bytes:
    if bundle.request.definition.report_type == "internet_summary":
        return _render_internet_summary_pdf(bundle)

    color_map = _build_color_map(bundle)
    pie_rows = _consolidate_categories(
        bundle.category_rows,
        total_amount_cents=bundle.metrics.total_amount_cents,
    )
    monthly_series = _select_monthly_chart_series(bundle)
    pie_image = _render_category_pie(pie_rows, color_map=color_map)
    monthly_image = _render_monthly_chart(bundle, series=monthly_series, color_map=color_map)
    styles = _build_styles()

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=LETTER, invariant=1, pageCompression=1)
    pdf.setTitle(bundle.request.title)
    pdf.setAuthor("Gowrox Finance")
    pdf.setSubject(bundle.request.definition.label)
    pdf.setCreator("Gowrox Finance Reports")

    _draw_page_background(pdf)
    page_number = 1
    y_top = _draw_report_family_header(pdf, bundle=bundle, styles=styles)
    row_gap = 14
    pie_row_height = 200
    pie_title_y = y_top
    pdf.setFont("Helvetica-Bold", 12)
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.drawString(MARGIN, pie_title_y, "Category Share")

    pie_row_top = pie_title_y - 10
    pie_row_bottom = pie_row_top - pie_row_height
    pie_gap = 12
    pie_width = (CONTENT_WIDTH - pie_gap) * 0.7
    legend_width = CONTENT_WIDTH - pie_width - pie_gap
    pie_x = MARGIN
    legend_x = pie_x + pie_width + pie_gap

    pdf.setStrokeColor(colors.HexColor("#e2e8f0"))
    pdf.setLineWidth(0.7)
    pdf.line(legend_x - (pie_gap / 2), pie_row_bottom + 6, legend_x - (pie_gap / 2), pie_row_top - 6)
    pdf.drawImage(
        ImageReader(BytesIO(pie_image)),
        pie_x,
        pie_row_bottom,
        width=pie_width,
        height=pie_row_height,
        preserveAspectRatio=True,
        mask="auto",
    )

    other_row = next((row for row in pie_rows if row.category_name == "Other"), None)
    shared_table, other_note = _shared_category_table(
        bundle,
        pie_rows=pie_rows,
        monthly_series=monthly_series,
        color_map=color_map,
        width=legend_width,
    )
    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.drawString(legend_x, pie_title_y, "Legend")
    if shared_table is not None:
        note_style = ParagraphStyle(
            "LegendOtherNote",
            parent=styles["small"],
            fontSize=7.2,
            leading=8.2,
            textColor=colors.HexColor("#334155"),
        )
        _, table_height = shared_table.wrap(legend_width, pie_row_height - 20)
        table_y = pie_row_top - 14 - table_height
        shared_table.drawOn(pdf, legend_x, table_y)
        note_top = table_y - 4
        if other_note:
            note_height = _draw_paragraph(
                pdf,
                escape(other_note),
                note_style,
                legend_x,
                note_top,
                legend_width,
            )
            del note_height
    else:
        pdf.setFont("Helvetica", 8.5)
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(legend_x, pie_row_top - 22, "No category activity in scope.")

    y_top = pie_row_bottom - row_gap
    pdf.setFont("Helvetica-Bold", 12)
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.drawString(MARGIN, y_top, "Monthly Category Totals")
    bar_chart_top = y_top - 10
    bar_chart_height = 218
    pdf.drawImage(
        ImageReader(BytesIO(monthly_image)),
        MARGIN,
        bar_chart_top - bar_chart_height,
        width=CONTENT_WIDTH,
        height=bar_chart_height,
        preserveAspectRatio=True,
        mask="auto",
    )

    _draw_footer(pdf, page_number=page_number, notes_preview=None)

    page_number = _draw_transactions_appendix(
        pdf,
        rows=bundle.transactions,
        styles=styles,
        start_page_number=page_number,
    )
    page_number = _draw_monthly_tax_breakdown_appendix(
        pdf,
        bundle=bundle,
        color_map=color_map,
        styles=styles,
        start_page_number=page_number,
    )

    if other_row and len(other_row.source_categories) > 5:
        page_number = _draw_category_breakdown_appendix(
            pdf,
            rows=bundle.category_rows,
            styles=styles,
            start_page_number=page_number,
        )

    pdf.save()
    return output.getvalue()
