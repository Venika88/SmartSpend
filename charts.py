"""charts.py - Plotly figures (dark navy theme, teal/green accents)."""
import pandas as pd
import plotly.graph_objects as go

import analyzer as an

PALETTE = ["#6B352A", "#A65E44", "#D59A55", "#B67B37", "#8A4938", "#C98A68", "#E3B95C", "#80665E"]
TEXT, MUTED, GRID = "#3D2924", "#80665E", "rgba(128,102,94,0.2)"


def _base(fig, height=340):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10), colorway=PALETTE,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=TEXT, family="Inter, Segoe UI, sans-serif"),
                      legend=dict(font=dict(color=MUTED)), hoverlabel=dict(bgcolor="#FFFCF2", font=dict(color=TEXT)))
    fig.update_xaxes(gridcolor=GRID, zeroline=False, color=MUTED)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, color=MUTED, tickprefix="₹")
    return fig


def _empty(msg="No data to display yet"):
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, font=dict(color=MUTED, size=15))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _base(fig, 300)


def pie_category(df):
    cs = an.category_summary(df)
    if cs.empty:
        return _empty()
    fig = go.Figure(go.Pie(labels=cs["Category"], values=cs["Total"], hole=0.62, sort=False,
                           marker=dict(line=dict(color="#FFFCF2", width=3)),
                           hovertemplate="%{label}<br>₹%{value:,.2f} (%{percent})<extra></extra>"))
    fig.update_layout(showlegend=True)
    fig.add_annotation(text=f"<b>₹{cs['Total'].sum():,.0f}</b><br><span style='font-size:11px;color:{MUTED}'>Total</span>",
                       showarrow=False, font=dict(size=18, color=TEXT))
    return _base(fig)


def bar_category(df):
    cs = an.category_summary(df)
    if cs.empty:
        return _empty()
    fig = go.Figure(go.Bar(x=cs["Category"], y=cs["Total"], marker_color=PALETTE[0],
                           text=[f"₹{v:,.0f}" for v in cs["Total"]], textposition="outside",
                           hovertemplate="%{x}<br>₹%{y:,.2f}<extra></extra>"))
    return _base(fig)


def line_daily(df):
    ds = an.daily_spending(df)
    if ds.empty:
        return _empty()
    fig = go.Figure(go.Scatter(x=ds["Date"], y=ds["Amount"], mode="lines+markers", name="Daily spend",
                               line=dict(color=PALETTE[0], width=2.5, shape="spline", smoothing=0.5),
                               fill="tozeroy", fillcolor="rgba(107,53,42,0.12)"))
    if len(ds) >= 7:   # 7-day moving average (simple statistic)
        fig.add_trace(go.Scatter(x=ds["Date"], y=ds["Amount"].rolling(7).mean(), mode="lines",
                                 name="7-day average", line=dict(color=PALETTE[1], width=2, dash="dot")))
    return _base(fig)


def line_monthly(df):
    ms = an.monthly_spending(df)
    if ms.empty:
        return _empty()
    fig = go.Figure(go.Scatter(x=ms["Month"], y=ms["Total"], mode="lines+markers",
                               line=dict(color=PALETTE[1], width=3), marker=dict(size=9)))
    return _base(fig)


def bar_monthly(df, budget=0.0):
    ms = an.monthly_spending(df)
    if ms.empty:
        return _empty()
    fig = go.Figure(go.Bar(x=ms["Month"], y=ms["Total"], marker_color=PALETTE[0],
                           text=[f"₹{v:,.0f}" for v in ms["Total"]], textposition="outside"))
    if budget and budget > 0:
        fig.add_hline(y=budget, line_dash="dash", line_color=PALETTE[3],
                      annotation_text="Monthly budget", annotation_font_color=PALETTE[3])
    return _base(fig)
