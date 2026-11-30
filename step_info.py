"""
What each part of the pre-run department map means, for its hover text and the
panel shown under the map when it is clicked.

Every step of care takes a random time, drawn for each patient from a
probability distribution set in model_classes.py (Scenario.init_sampling).
This module describes those distributions in plain terms (average, the range
9 in 10 patients fall within, a rough text plot) and explains how a real
project would choose them from historical records. The model itself uses
textbook values (Nelson 2013), so the "records" shown are made up, and say so.
"""

import math
from statistics import NormalDist

import plotly.graph_objects as go
import streamlit as st

from distributions import Exponential, Lognormal, Normal
from helper_functions import WAIT_LIMIT_MINS, format_minutes
from model_classes import load_nelson_arrivals

# Share of patients inside the "typical range": the 5th to 95th percentile
TYPICAL_LOW, TYPICAL_HIGH = 0.05, 0.95

# Made-up records drawn for the illustrative histogram (fixed seed, so the
# chart is the same every time)
EXAMPLE_RECORDS = 300
EXAMPLE_SEED = 2024

SPARK_CHARS = "▁▂▃▄▅▆▇█"
# Font for the sparklines: only these characters of it are loaded (style.css)
SPARK_FONT = "Noto Sans Mono, monospace"
SPARK_WIDTH = 12

# One entry per step of care. `mean`, `var` and `floor` name the Scenario
# attributes holding the distribution's parameters, as init_sampling uses them
# (each variance is turned into a standard deviation there).
STEPS = {
    "triage": dict(
        title="Triage",
        resource="n_triage",
        room="triage cubicle",
        shape="exponential",
        mean="triage_mean",
        what=(
            "Every patient signs in and is triaged: a quick assessment of how "
            "unwell they are, which decides whether they take the trauma route."
        ),
        record="the time each triage started and finished",
        why_shape=(
            "An exponential curve: most triages are very quick, and a few take "
            "much longer."
        ),
    ),
    "reg": dict(
        title="Registration",
        resource="n_reg",
        room="registration cubicle",
        shape="lognormal",
        mean="reg_mean",
        var="reg_var",
        what="Non-trauma patients are registered: their details are taken and checked.",
        record="when each registration started and finished",
        why_shape=(
            "A lognormal curve: times can't be negative, most cluster around the "
            "average, and a few run long."
        ),
    ),
    "exam": dict(
        title="Examination",
        resource="n_exam",
        room="examination room",
        shape="normal",
        mean="exam_mean",
        var="exam_var",
        floor="exam_min",
        what="A clinician examines each non-trauma patient and decides whether they need treatment.",
        record="when each examination started and finished",
        why_shape=(
            "A normal (bell-shaped) curve: times spread evenly either side of the "
            "average. A floor stops it ever giving an impossibly short exam."
        ),
    ),
    "nt_treat": dict(
        title="Non-trauma treatment",
        resource="n_cubicles_1",
        room="treatment cubicle",
        shape="lognormal",
        mean="non_trauma_treat_mean",
        var="non_trauma_treat_var",
        what="Non-trauma patients who need it are treated in a cubicle, then go home.",
        record="when each treatment started and finished",
        why_shape=(
            "A lognormal curve: times can't be negative, most cluster around the "
            "average, and a few run long."
        ),
    ),
    "stab": dict(
        title="Trauma stabilisation",
        resource="n_trauma",
        room="stabilisation bay",
        shape="exponential",
        mean="trauma_mean",
        what="Trauma patients are stabilised in a resuscitation bay before treatment.",
        record="when each patient arrived in, and left, a stabilisation bay",
        why_shape=(
            "An exponential curve: many patients are stabilised fairly quickly, "
            "but some take many hours."
        ),
    ),
    "t_treat": dict(
        title="Trauma treatment",
        resource="n_cubicles_2",
        room="treatment cubicle",
        shape="lognormal",
        mean="trauma_treat_mean",
        var="trauma_treat_var",
        what="Once stable, trauma patients are treated in a cubicle, then leave.",
        record="when each treatment started and finished",
        why_shape=(
            "A lognormal curve: times can't be negative, most cluster around the "
            "average, and a few run long."
        ),
    ),
}

# The step each room type belongs to (keyed by the slider / Scenario attribute)
STEP_BY_RESOURCE = {info["resource"]: step for step, info in STEPS.items()}

# What the people in each waiting area are waiting for, in a sentence
WAITING_FOR = {
    "triage": "triage",
    "reg": "registration",
    "exam": "an examination",
    "nt_treat": "treatment",
    "stab": "a stabilisation bay",
    "t_treat": "treatment",
}

# The two places patients' routes split, keyed as in the map's hit markers
SPLITS = {
    "split_trauma": dict(
        title="Trauma or non-trauma?",
        slider="🚑 Probability that a new arrival is a trauma patient",
        record="the share of past attendances that triage sent down the trauma route",
    ),
    "split_treat": dict(
        title="Treatment or home?",
        slider="🤒 Probability that a non-trauma patient will need treatment",
        record=(
            "the share of past non-trauma patients who needed treatment after "
            "their examination"
        ),
    ),
}


class StepDuration:
    """
    How long one step takes in the model, as a distribution: its average,
    density (``pdf``) and percentiles (``quantile``).

    Worked out exactly from the parameters (no sampling), with the standard
    library, so there's nothing extra to install for the in-browser build.
    """

    def __init__(self, step, scenario):
        info = STEPS[step]
        self.shape = info["shape"]
        self.mean = getattr(scenario, info["mean"])
        # As in Scenario.init_sampling: the stored value is a variance
        self.sd = math.sqrt(getattr(scenario, info["var"])) if "var" in info else None
        self.floor = getattr(scenario, info["floor"]) if "floor" in info else None
        if self.shape == "lognormal":
            # The model's own conversion to the underlying normal's mu and sigma
            lognormal = Lognormal(self.mean, self.sd)
            self._log = NormalDist(lognormal.mu, lognormal.sigma)
        elif self.shape == "normal":
            self._normal = NormalDist(self.mean, self.sd)

    def pdf(self, x):
        if x <= 0:
            return 0.0
        if self.shape == "exponential":
            return math.exp(-x / self.mean) / self.mean
        if self.shape == "lognormal":
            return self._log.pdf(math.log(x)) / x
        return self._normal.pdf(x)

    def quantile(self, p):
        if self.shape == "exponential":
            return -self.mean * math.log(1 - p)
        if self.shape == "lognormal":
            return math.exp(self._log.inv_cdf(p))
        value = self._normal.inv_cdf(p)
        return value if self.floor is None else max(self.floor, value)

    def typical_range(self):
        return self.quantile(TYPICAL_LOW), self.quantile(TYPICAL_HIGH)

    def plot_range(self):
        """The stretch of time worth plotting: nearly every patient falls in it."""
        low = 0 if self.shape == "exponential" else self.quantile(0.001)
        return low, self.quantile(0.995)

    def example_records(self):
        """Made-up records, drawn with the model's own distribution classes."""
        if self.shape == "exponential":
            dist = Exponential(self.mean, random_seed=EXAMPLE_SEED)
        elif self.shape == "lognormal":
            dist = Lognormal(self.mean, self.sd, random_seed=EXAMPLE_SEED)
        else:
            dist = Normal(self.mean, self.sd, minimum=self.floor, random_seed=EXAMPLE_SEED)
        return dist.sample(size=EXAMPLE_RECORDS)


def minutes_text(minutes):
    """Like format_minutes, but "under 1 min" rather than "0 min"."""
    return "under 1 min" if minutes < 0.5 else format_minutes(minutes)


def range_text(duration):
    """E.g. "9 in 10 take 3-8 min", or "9 in 10 take under 9 min"."""
    low, high = duration.typical_range()
    if low < 0.5:
        return f"9 in 10 take under {format_minutes(high)}"
    if high < 60:
        return f"9 in 10 take {low:.0f}-{high:.0f} min"
    return f"9 in 10 take {minutes_text(low)} to {format_minutes(high)}"


def sparkline(duration):
    """A rough text plot of the distribution's shape, e.g. "▁▂▅█▇▅▃▂▁▁"."""
    low, high = duration.plot_range()
    step = (high - low) / SPARK_WIDTH
    # The density in the middle of each of SPARK_WIDTH slices of the range
    heights = [duration.pdf(low + step * (i + 0.5)) for i in range(SPARK_WIDTH)]
    top = max(heights)
    last = len(SPARK_CHARS) - 1
    return "".join(SPARK_CHARS[round(h / top * last)] for h in heights)


# ---- hover text for the map --------------------------------------------------


def step_hover(step, scenario):
    """Hover text for a step's rooms (after the room count)."""
    duration = StepDuration(step, scenario)
    low, high = duration.plot_range()
    return (
        f"<b>{STEPS[step]['title']}</b><br>"
        f"Average {minutes_text(duration.mean)} · {range_text(duration)}<br>"
        # Larger, so the block characters show the shape rather than a flat
        # line, after a blank line: plotly spaces lines for the normal size.
        # In one font (loaded in style.css), so the bars share a baseline.
        f"<br><span style='font-size:22px;font-family:{SPARK_FONT}'>"
        f"{sparkline(duration)}</span><br>"
        f"<span style='font-size:11px'>{minutes_text(low)} → {format_minutes(high)}</span><br>"
        "<i>Click for where these numbers come from</i>"
    )


def wait_hover(step):
    return (
        f"<b>Waiting for {WAITING_FOR[step]}</b><br>"
        "How long people wait isn't set in advance:<br>"
        "it's what the simulation works out.<br>"
        "<i>Click for more</i>"
    )


def arrivals_hover(arrivals_per_day):
    return (
        f"<b>Arrivals</b><br>~{arrivals_per_day:,.0f} patients a day, "
        "busiest around midday<br><i>Click to see the hourly pattern</i>"
    )


def split_hover(split, share):
    return (
        f"<b>{SPLITS[split]['title']}</b><br>"
        f"Each patient has a {share:.0%} chance, set by the slider.<br>"
        "<i>Click for more</i>"
    )


# ---- the panel under the map -------------------------------------------------


def _close_details():
    st.session_state["preview_step"] = None


def _open_details(step):
    st.session_state["preview_step"] = step


def _duration_chart(duration):
    """Made-up records as a histogram, with the fitted curve and typical range."""
    low, high = duration.plot_range()
    typical_low, typical_high = duration.typical_range()
    records = duration.example_records()

    fig = go.Figure()
    fig.add_vrect(
        x0=typical_low,
        x1=typical_high,
        fillcolor="rgba(31, 177, 185, 0.18)",
        line_width=0,
        annotation_text="9 in 10 patients",
        annotation_position="top left",
        annotation_font_color="rgba(250, 250, 250, 0.75)",
        # A line below the average's label, which can sit right next to it
        annotation_yshift=-18,
    )
    fig.add_histogram(
        x=records[records <= high],
        xbins=dict(start=low, end=high, size=(high - low) / 30),
        histnorm="probability density",
        marker_color="rgba(160, 175, 200, 0.55)",
        name="Example records (made up)",
        hovertemplate="%{y:.3f}<extra>Example records</extra>",
    )
    xs = [low + (high - low) * i / 200 for i in range(201)]
    fig.add_scatter(
        x=xs,
        y=[duration.pdf(x) for x in xs],
        mode="lines",
        line=dict(color="#ffe600", width=3),
        name="Fitted curve (what the model uses)",
        hoverinfo="skip",
    )
    fig.add_vline(
        x=duration.mean,
        line_dash="dash",
        line_color="rgba(250, 250, 250, 0.8)",
        annotation_text=f"Average {minutes_text(duration.mean)}",
        annotation_position="top right",
    )
    if duration.floor is not None and duration.floor > low:
        fig.add_vline(x=duration.floor, line_color="#D45E5E")
    fig.update_layout(
        height=330,
        margin=dict(l=10, r=10, t=30, b=10),
        bargap=0.05,
        legend=dict(orientation="h", x=0, y=-0.25, xanchor="left", yanchor="top"),
        yaxis=dict(showticklabels=False, title="How common"),
        xaxis=dict(title="Minutes", range=[low, high]),
    )
    return fig


def _arrivals_chart(demand_multiplier):
    profile = load_nelson_arrivals()
    # "6AM-7AM" -> "6am"
    hours = [period.split("-")[0].lower() for period in profile["period"]]
    fig = go.Figure(
        go.Bar(
            x=hours,
            y=profile["arrival_rate"] * demand_multiplier,
            marker_color="rgba(92, 206, 168, 0.8)",
            hovertemplate="%{x}: ~%{y:.0f} patients an hour<extra></extra>",
        )
    )
    fig.update_layout(
        height=330,
        margin=dict(l=10, r=10, t=10, b=10),
        yaxis_title="Patients an hour (average)",
        xaxis=dict(title="Hour starting", tickangle=-45),
    )
    return fig


def show_step_details(step, scenario, demand_multiplier):
    """
    The panel under the map for whatever was clicked on it, or a hint if
    nothing has been. ``step`` is a STEPS key, "wait_<STEPS key>",
    "arrivals" or a SPLITS key.
    """
    if step is None:
        st.markdown(
            '<div class="preview-caption">Hover over or click a room, a waiting '
            "area, the entrance or a route label to see how the model represents "
            "it.</div>",
            unsafe_allow_html=True,
        )
        return

    with st.container(border=True, key="step_details"):
        title_col, close_col = st.columns([5, 1], vertical_alignment="center")
        close_col.button(
            "✕ Close", key="close_step_details", on_click=_close_details, width="stretch"
        )

        if step in STEPS:
            info = STEPS[step]
            duration = StepDuration(step, scenario)
            title_col.subheader(f"{info['title']}: how long does it take?")
            chart_col, text_col = st.container(key="reflow_stack_step_details").columns(
                [1.1, 1]
            )
            chart_col.plotly_chart(
                _duration_chart(duration), width="stretch", config={"displayModeBar": False}
            )
            floor = (
                f" It's never shorter than {minutes_text(duration.floor)}."
                if duration.floor is not None
                else ""
            )
            text_col.markdown(
                f"""
{info['what']}

**In the model**, each patient's time here is drawn at random from the
yellow curve. On average it takes **{minutes_text(duration.mean)}**, and
{range_text(duration)} (the shaded range).{floor}

**Where these numbers come from.** In a real project, they would be
worked out from historical records:

1. Collect {info['record']} for past patients, e.g. from the ED system's timestamps.
2. Pick a curve shape that matches them. {info['why_shape']}
3. Fit its average and spread to the records.
4. Check the fitted curve against the records (as with the grey bars and
   yellow line here), then let the simulation draw from it.
"""
            )
            text_col.caption(
                "This teaching model uses example values from Nelson (2013), not a "
                "real hospital's records, and the grey bars are made up to show "
                "the idea."
            )

        elif step.startswith("wait_"):
            next_step = step.removeprefix("wait_")
            title_col.subheader(f"Waiting for {WAITING_FOR[next_step]}")
            st.markdown(
                f"""
Unlike the time each step takes, **waiting time isn't something we give the
model: it's what the model tells us.**

A patient waits here whenever every {STEPS[next_step]['room']} is
busy. How long that is depends on how many patients arrive, how long each
step takes, and how many rooms you open. Run the simulation to see the waits;
the department's target is under {WAIT_LIMIT_MINS // 60} hours at every step.
"""
            )
            st.button(
                f"See how long {STEPS[next_step]['title'].lower()} takes →",
                key="details_next_step",
                on_click=_open_details,
                args=(next_step,),
            )

        elif step == "arrivals":
            title_col.subheader("When do patients arrive?")
            chart_col, text_col = st.container(key="reflow_stack_step_details").columns(
                [1.1, 1]
            )
            chart_col.plotly_chart(
                _arrivals_chart(demand_multiplier),
                width="stretch",
                config={"displayModeBar": False},
            )
            text_col.markdown(
                """
Patients don't arrive at a steady rate: there are far more around midday
and early evening than overnight. The chart shows the average number arriving
in each hour of the day (scaled by the demand slider).

**In the model**, arrivals are random around these averages, so one Tuesday
lunchtime might bring 40 patients and the next 52. (Technically, a
time-varying Poisson process, sampled by thinning.)

**Where these numbers come from.** In a real project, you'd average past
attendances by hour of the day, often separately for each day of the week.
"""
            )
            text_col.caption(
                "This profile is the example clinic in Nelson (2013), with low "
                "overnight rates added so the department is open around the clock."
            )

        else:
            info = SPLITS[step]
            title_col.subheader(info["title"])
            st.markdown(
                f"""
For each patient, the model makes a weighted coin flip, with the chance set by
the **{info['slider']}** slider. Over many patients the shares come out close
to the slider's value, but any one hour can have more or fewer.

**In a real project**, this would be {info['record']}.
"""
            )
