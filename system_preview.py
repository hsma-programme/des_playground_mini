"""
A live map of the emergency department, shown before the first run.

Uses the animation's hospital layout, with no patients in it. As the sidebar
sliders move it shows how many rooms are open at each stage (out of the most
the slider allows) and which routes patients take: each arrow is as thick as
the share of patients taking that route.
"""

import base64
import io
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st
from PIL import Image

from hospital_layout import (
    FLOW_PATHS,
    IMG_H,
    IMG_W,
    NO_ARROW_TIP,
    PLOT_H,
    PLOT_W,
    px_to_plot,
)
from step_info import (
    STEP_BY_RESOURCE,
    arrivals_hover,
    split_hover,
    step_hover,
    wait_hover,
)

BACKGROUND_PATH = (
    Path(__file__).parent
    / "resources"
    / "Full Model Background Image - Hospital Layout (no arrows).png"
)

# Width the backdrop is shrunk to before it is sent to the browser. The full
# 3600 px image would be sent again every time a slider moves.
BACKGROUND_SEND_WIDTH = 1800

# The animation draws the image at half opacity (vidigi's default), so the
# patients stand out. With no patients on it, the preview can be brighter.
BACKGROUND_OPACITY = 0.65

# Arrow colours: the floor-line colours in resources/make_hospital_background.py
FLOW_COLOURS = {
    "green": "rgb(92, 206, 168)",
    "red": "rgb(240, 92, 92)",
    "blue": "rgb(64, 152, 244)",
}

# Pill colours for the route labels (darker, so white text reads on them)
LABEL_COLOURS = {
    "all": "rgb(36, 128, 98)",
    "trauma": "rgb(190, 52, 60)",
    "non_trauma": "rgb(36, 108, 196)",
    "nt_treated": "rgb(36, 108, 196)",
    "nt_home": "rgb(36, 108, 196)",
}

# Arrow thickness (px) for no patients and for every patient
MIN_FLOW_WIDTH = 1.5
MAX_FLOW_WIDTH = 11

# Arrowheads are drawn as triangles in image pixels, but line widths are in
# screen pixels. This is roughly how many image pixels one screen pixel covers
# with the map at a typical desktop width (the 3600 px image about 1200 px wide).
IMG_PX_PER_SCREEN_PX = 3.0

# Arrowhead size in screen pixels, for a line `width` screen pixels thick
def _head_length(width):
    return 0.9 * width + 5


def _head_half_width(width):
    return 0.6 * width + 3.5


# Shortest stretch of line (screen pixels) left showing before an arrowhead
MIN_STUB = 5

# On a short last stretch an arrowhead shrinks to fit, but no smaller than this
# share of its full size
MIN_HEAD_SCALE = 0.6

# Room markers. Same size, colour and opacity as the animation's, and laid
# out the same way: vidigi puts the first room 10 units left of the stage's
# anchor and each next one 10 further left, 10 units below the anchor.
ROOM_GAP = 10
ROOM_OFFSET_Y = -10
ROOM_SIZE = 12
ROOM_COLOUR = "LightSkyBlue"
ROOM_OPACITY = 0.8

# Slots for rooms that could be opened but aren't: faint outlines
CLOSED_ROOM_SIZE = ROOM_SIZE - 2
CLOSED_ROOM_COLOUR = "rgba(60, 70, 90, 0.45)"
CLOSED_ROOM_LINE = 1.5

# How a bay looks on the page: the image's bay colour, rgb(196, 230, 232),
# at BACKGROUND_OPACITY over the dark page. The caption's example icons sit on
# a chip of this colour, as the faint outlines can't be seen on the page itself.
BAY_ON_PAGE = "rgb(137, 158, 160)"


def room_icon_html(open_room):
    """
    An example room marker for the caption: an open room if ``open_room``, else
    one that could be opened. Drawn on a bay-coloured chip, as on the map.
    """
    if open_room:
        size = ROOM_SIZE
        dot = f"background:{ROOM_COLOUR};opacity:{ROOM_OPACITY};"
    else:
        # Plotly's marker size includes the outline; CSS adds a border outside
        size = CLOSED_ROOM_SIZE - 2 * CLOSED_ROOM_LINE
        dot = f"border:{CLOSED_ROOM_LINE}px solid {CLOSED_ROOM_COLOUR};"
    return (
        f'<span style="display:inline-flex;align-items:center;'
        f"justify-content:center;width:20px;height:16px;border-radius:4px;"
        f'background:{BAY_ON_PAGE};vertical-align:-3px;margin:0 2px;">'
        f'<span style="display:inline-block;width:{size}px;height:{size}px;'
        f'border-radius:50%;{dot}"></span></span>'
    )

# What each room type is called in the hover text, by Scenario attribute
ROOM_NAMES = {
    "n_triage": "Triage cubicles",
    "n_reg": "Registration cubicles",
    "n_exam": "Examination rooms",
    "n_cubicles_1": "Non-trauma treatment cubicles",
    "n_trauma": "Trauma stabilisation bays",
    "n_cubicles_2": "Trauma treatment cubicles",
}

# Where each route label sits, in image pixels
FLOW_LABELS = {
    # Inside the triage room, above the waiting room
    "all": (530, 105),
    # In the corridor, by the two routes out of triage
    "trauma": (1255, 590),
    "non_trauma": (1255, 815),
    # In the corridor, either side of the dotted route home
    "nt_home": (2950, 640),
    "nt_treated": (2950, 790),
}


@st.cache_resource(show_spinner=False)
def background_data_uri():
    """The no-arrows backdrop, shrunk and encoded once for every session."""
    image = Image.open(BACKGROUND_PATH)
    height = round(image.height * BACKGROUND_SEND_WIDTH / image.width)
    image = image.resize((BACKGROUND_SEND_WIDTH, height), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def flow_shares(prob_trauma, non_trauma_treat_p):
    """Share of all arrivals taking each route (keys as in FLOW_PATHS)."""
    non_trauma = 1 - prob_trauma
    return {
        "all": 1.0,
        "trauma": prob_trauma,
        "non_trauma": non_trauma,
        "nt_treated": non_trauma * non_trauma_treat_p,
        "nt_home": non_trauma * (1 - non_trauma_treat_p),
    }


def flow_label(flow, share, arrivals_per_day, non_trauma_treat_p):
    """E.g. "<b>Trauma</b> 30% · ~80 a day"."""
    per_day = f"~{share * arrivals_per_day:,.0f} a day"
    if flow == "all":
        return f"<b>~{arrivals_per_day:,.0f} arrivals a day</b>"
    # The split after examination is a share of non-trauma patients, which is
    # what the slider sets, so show that rather than the share of everyone
    name, pct = {
        "trauma": ("Trauma", share),
        "non_trauma": ("Non-trauma", share),
        "nt_treated": ("Need treatment", non_trauma_treat_p),
        "nt_home": ("Go home after exam", 1 - non_trauma_treat_p),
    }[flow]
    return f"<b>{name}</b> {pct:.0%} · {per_day}"


def _add_route(fig, flow, colour, points, share, arrow_tip):
    """One route: a line as thick as its share, ending in an arrowhead."""
    if share > 0:
        width = MIN_FLOW_WIDTH + (MAX_FLOW_WIDTH - MIN_FLOW_WIDTH) * share
        dash = "dot" if flow == "nt_home" else None
        opacity = 1.0
    else:
        # Nobody takes this route, but keep it visible
        width, dash, opacity = 1, "dot", 0.3

    # Work in image pixels, which (unlike plot units) are the same size across
    # and down, so the arrowhead keeps its shape
    points = list(points)
    (px0, py0), (px1, py1) = points[-2], points[-1]
    seg_length = ((px1 - px0) ** 2 + (py1 - py0) ** 2) ** 0.5
    dx, dy = (px1 - px0) / seg_length, (py1 - py0) / seg_length
    scale = IMG_PX_PER_SCREEN_PX

    head = None
    if arrow_tip:
        head_length = _head_length(width) * scale
        stub = MIN_STUB * scale
        # The tip stays where the route ends, at the edge of the area it leads
        # to. On a short last stretch, shrink the head so some line still
        # shows before it.
        fit = (seg_length - stub) / head_length
        head_scale = min(1, max(MIN_HEAD_SCALE, fit))
        head_length *= head_scale
        half_width = _head_half_width(width) * scale * head_scale
        tip = (px1, py1)
        base = (tip[0] - dx * head_length, tip[1] - dy * head_length)
        points[-1] = base
        head = [
            tip,
            (base[0] - dy * half_width, base[1] + dx * half_width),
            (base[0] + dy * half_width, base[1] - dx * half_width),
            tip,
        ]
    else:
        # The route carries on as another one from here: run on by half the
        # line's width so the two meet in a square corner, not a notch
        run_on = width / 2 * scale
        points[-1] = (px1 + dx * run_on, py1 + dy * run_on)

    xs, ys = zip(*(px_to_plot(x, y) for x, y in points))
    fig.add_trace(
        go.Scatter(
            x=xs,
            y=ys,
            mode="lines",
            line=dict(color=FLOW_COLOURS[colour], width=width, dash=dash),
            opacity=opacity,
            hoverinfo="skip",
            showlegend=False,
        )
    )
    if head:
        head_x, head_y = zip(*(px_to_plot(x, y) for x, y in head))
        fig.add_trace(
            go.Scatter(
                x=head_x,
                y=head_y,
                mode="lines",
                fill="toself",
                fillcolor=FLOW_COLOURS[colour],
                line=dict(width=0),
                opacity=opacity,
                hoverinfo="skip",
                showlegend=False,
            )
        )


# Clicking a point selects it, and plotly then fades every unselected point.
# The map's markers keep their look whatever is clicked.
KEEP_LOOK = dict(
    selected=dict(marker=dict(opacity=1)),
    unselected=dict(marker=dict(opacity=1)),
)

# Invisible markers that make an area of the map hoverable and clickable
HIT_MARKER = dict(color="rgba(0, 0, 0, 0)", size=22)

# Which click target each route label belongs to (keyed as FLOW_LABELS)
LABEL_TARGETS = {
    "all": "arrivals",
    "trauma": "split_trauma",
    "non_trauma": "split_trauma",
    "nt_home": "split_treat",
    "nt_treated": "split_treat",
}


def _add_hit_area(fig, xs, ys, target, hover):
    """Invisible markers at (xs, ys): hovering shows `hover`, clicking picks `target`."""
    fig.add_trace(
        go.Scatter(
            x=list(xs),
            y=list(ys),
            mode="markers",
            marker=HIT_MARKER,
            customdata=[[target]] * len(xs),
            hovertemplate=hover + "<extra></extra>",
            showlegend=False,
            **KEEP_LOOK,
        )
    )


def _points_along(points, spacing=25):
    """Points every `spacing` image pixels along a route, in plot units."""
    along = [points[0]]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        n = max(1, round(length / spacing))
        along += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(1, n + 1)]
    return [px_to_plot(x, y) for x, y in along]


def system_preview_figure(
    event_position_df,
    room_counts,
    slider_max,
    prob_trauma,
    non_trauma_treat_p,
    arrivals_per_day,
    scenario,
):
    """
    The emergency department as it is set up in the sidebar, before any patients.

    Params:
    ------
    event_position_df: pd.DataFrame
        The animation's stage positions (``EVENT_POSITION_DF`` in app_model.py).
        Rows with a ``resource`` give where each room type is drawn.
    room_counts, slider_max: dict
        Rooms open, and the most the slider allows, by Scenario attribute
        (e.g. ``"n_triage"``).
    prob_trauma, non_trauma_treat_p: float
        The patient mix sliders.
    arrivals_per_day: float
        Expected arrivals in a day, for the "~N a day" labels.
    scenario: model_classes.Scenario
        The model as set up, for each step's time in the hover text.

    Rooms, waiting areas, the entrance and the route labels can be clicked:
    each clicked point's ``customdata`` names what was clicked, for
    step_info.show_step_details.
    """
    fig = go.Figure()

    # ---- routes, thickest last so they sit on top --------------------------
    shares = flow_shares(prob_trauma, non_trauma_treat_p)
    for flow, colour, points in sorted(FLOW_PATHS, key=lambda p: shares[p[0]]):
        _add_route(
            fig,
            flow,
            colour,
            points,
            shares[flow],
            arrow_tip=points[0] not in NO_ARROW_TIP,
        )

    # ---- rooms: open ones as the animation draws them, the rest faded -------
    stages = event_position_df[event_position_df["resource"].notna()]
    for stage in stages.itertuples():
        open_rooms = int(room_counts[stage.resource])
        max_rooms = slider_max[stage.resource]
        step = STEP_BY_RESOURCE[stage.resource]
        rooms = f"{ROOM_NAMES[stage.resource]}: {open_rooms} open (up to {max_rooms})"
        about_step = step_hover(step, scenario)
        slots_x = [stage.x - ROOM_GAP * (i + 1) for i in range(max_rooms)]
        y = stage.y + ROOM_OFFSET_Y
        fig.add_trace(
            go.Scatter(
                x=slots_x[open_rooms:],
                y=[y] * (max_rooms - open_rooms),
                mode="markers",
                marker=dict(
                    symbol="circle-open",
                    size=CLOSED_ROOM_SIZE,
                    color=CLOSED_ROOM_COLOUR,
                    line=dict(width=CLOSED_ROOM_LINE),
                ),
                customdata=[[step]] * (max_rooms - open_rooms),
                hovertemplate=(
                    f"{rooms} - this one isn't open<br><br>{about_step}<extra></extra>"
                ),
                showlegend=False,
                **KEEP_LOOK,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=slots_x[:open_rooms],
                y=[y] * open_rooms,
                mode="markers",
                marker=dict(color=ROOM_COLOUR, size=ROOM_SIZE),
                opacity=ROOM_OPACITY,
                customdata=[[step]] * open_rooms,
                hovertemplate=f"{rooms}<br><br>{about_step}<extra></extra>",
                showlegend=False,
                **KEEP_LOOK,
            )
        )
        # Count badge above the right-hand end of the row of rooms
        fig.add_annotation(
            # Right-aligned with the right-hand end of the bay
            x=stage.x - 2,
            y=stage.y + 24,
            xanchor="right",
            text=f"<b>{open_rooms}</b> of {max_rooms} open",
            showarrow=False,
            font=dict(size=11, color="white"),
            bgcolor="rgba(20, 30, 45, 0.75)",
            borderpad=2,
        )

    # ---- route labels -------------------------------------------------------
    for flow, (x, y) in FLOW_LABELS.items():
        label_x, label_y = px_to_plot(x, y)
        fig.add_annotation(
            x=label_x,
            y=label_y,
            text=flow_label(flow, shares[flow], arrivals_per_day, non_trauma_treat_p),
            showarrow=False,
            font=dict(size=12, color="white"),
            bgcolor=LABEL_COLOURS[flow],
            bordercolor="rgba(255, 255, 255, 0.85)",
            borderwidth=1,
            borderpad=4,
            opacity=1 if shares[flow] > 0 else 0.55,
        )

    # ---- click targets beyond the rooms -------------------------------------
    # Waiting areas: over the seats vidigi puts queueing patients in (10 to a
    # row, 10 apart, leftwards from the queue's anchor; rows 22 apart)
    resource_steps = dict(zip(stages["event"], stages["resource"].map(STEP_BY_RESOURCE)))
    queues = event_position_df[event_position_df["event"].str.endswith("_wait_begins")]
    for queue in queues.itertuples():
        step = resource_steps[queue.event.replace("_wait_begins", "_begins")]
        seats = [(queue.x - 10 * k, queue.y + 22 * row) for row in range(3) for k in range(10)]
        _add_hit_area(fig, *zip(*seats), f"wait_{step}", wait_hover(step))

    # The entrance: along the arrow in from the door
    entrance = next(points for flow, _, points in FLOW_PATHS if flow == "all")
    _add_hit_area(
        fig, *zip(*_points_along(entrance)), "arrivals", arrivals_hover(arrivals_per_day)
    )

    # Route labels: a short row of targets under each pill
    for flow, (x, y) in FLOW_LABELS.items():
        target = LABEL_TARGETS[flow]
        label_x, label_y = px_to_plot(x, y)
        hover = (
            arrivals_hover(arrivals_per_day)
            if target == "arrivals"
            else split_hover(
                target, prob_trauma if target == "split_trauma" else non_trauma_treat_p
            )
        )
        offsets = range(-30, 31, 10)
        _add_hit_area(
            fig, [label_x + dx for dx in offsets], [label_y] * len(offsets), target, hover
        )

    # ---- backdrop and axes -------------------------------------------------
    fig.add_layout_image(
        source=background_data_uri(),
        xref="x domain",
        yref="y domain",
        x=0,
        y=1,
        sizex=1,
        sizey=1,
        xanchor="left",
        yanchor="top",
        sizing="stretch",
        opacity=BACKGROUND_OPACITY,
        layer="below",
    )
    axis = dict(
        showticklabels=False,
        showgrid=False,
        zeroline=False,
        fixedrange=True,
        title=None,
    )
    fig.update_xaxes(range=[0, PLOT_W], constrain="domain", **axis)
    # Keep the image's shape whatever the chart's width
    fig.update_yaxes(
        range=[0, PLOT_H],
        scaleanchor="x",
        scaleratio=(IMG_H / IMG_W) / (PLOT_H / PLOT_W),
        constrain="domain",
        **axis,
    )
    fig.update_layout(
        margin=dict(l=0, r=0, t=0, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        hovermode="closest",
        hoverlabel=dict(font_size=13, align="left"),
    )
    return fig
