"""TradeGuard dashboard (Role 5). Each screen answers one question:

1. Alerts: which payment should I look at first?
2. One alert: what is wrong with this payment?
3. Watch list: which payments have no flag yet, but look risky while we wait for the goods?
4. Linked companies: which groups of companies are connected?
5. One group: what do these companies share?

Where goods did arrive, an alert's page shows two bars: money sent on top, goods below. Orange marks
the part that does not match. It means "check this", never "this is fraud".

Reads alerts, flags, matches and company_links from --outputs, and payments, declarations and
companies from --input. It writes nothing.

Run from the repo root, after the pipeline:
    streamlit run src/app.py
    streamlit run src/app.py -- --input samples
"""

import argparse
import base64
from collections import Counter
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import network
from explain import (SNAPSHOT_DATE, days_waiting, join_words, link_words, long_date, read_detail, read_table, risk_level,
                     shorten, to_number, usd)

FIRST_ALERTS, MORE_ALERTS = 5, 10  # a short list first, so it is clear where to start

HARBOUR, SLATE, TIDE, SAFFRON, PALE, LINE = "#0E3A44", "#4B636A", "#1F7383", "#F4A408", "#FFF1D1", "#D3DFE1"
STRIPES = f"repeating-linear-gradient(135deg, {SAFFRON} 0 12px, {HARBOUR} 12px 18px)"

FLAG_NAMES = {
    "no_arrival": "Nothing arrived",
    "undervalued": "Under-declared",
    "overpriced": "Overpriced",
    "wrong_goods": "Different goods",
}
AMOUNTS = {"Any amount": 0, "Over USD 50,000": 50_000, "Over USD 100,000": 100_000, "Over USD 250,000": 250_000}

LOGO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<path d="M2 8H62V27H2Z" fill="#EDF3F3"/><path d="M2 35H36L29 54H2Z" fill="#EDF3F3"/>'
    f'<path d="M44 41H62V60H37Z" fill="{SAFFRON}"/></svg>'
)


# ---------- Data ----------

@st.cache_data(show_spinner="Loading payments")
def load_tables(input_folder, output_folder, file_times):
    """Read every table once. file_times is only there to reload when a file changes."""
    inputs, outputs = Path(input_folder), Path(output_folder)
    return {
        "payments": read_table(inputs / "payments.csv", ["amount_usd"]),
        "declarations": read_table(inputs / "declarations.csv", ["quantity_kg", "declared_value_usd"]),
        "companies": read_table(inputs / "companies.csv"),
        "alerts": read_table(outputs / "alerts.csv", ["amount_usd", "risk_score", "rank"]),
        "flags": read_table(outputs / "flags.csv", ["days_since_payment"]),
        "matches": read_table(outputs / "matches.csv", ["match_score"]),
        "links": read_table(outputs / "company_links.csv", ["cluster_size", "linked_flagged_count"]),
    }


def needed_files(input_folder, output_folder):
    return [Path(input_folder) / f"{name}.csv" for name in ("payments", "declarations", "companies")] + [
        Path(output_folder) / f"{name}.csv" for name in ("alerts", "flags", "matches", "company_links")]


@st.cache_data(show_spinner=False)
def build_alerts(_tables, file_times):
    """Return one dictionary per row of alerts.csv, highest risk first, with its company name and flags.

    A payment on the watch list has no flags.
    """
    payments = _tables["payments"].set_index("payment_id").to_dict("index")
    names = dict(zip(_tables["companies"]["tin"], _tables["companies"]["company_name"]))
    flags = {key: rows.to_dict("records") for key, rows in _tables["flags"].groupby("payment_id")}
    alerts = []
    for row in _tables["alerts"].sort_values("rank").to_dict("records"):
        company = names.get(row["importer_tin"]) or f"TIN {row['importer_tin']}"
        found = {flag["flag_type"]: flag for flag in flags.get(row["payment_id"], [])}
        alerts.append({**payments[row["payment_id"]], **row, "company": company, "flags": found})
    return alerts


def sentence_html(text):
    """Escape text for the page, and keep each amount on one line."""
    return escape(text).replace("USD ", "USD&nbsp;")


def risk_text(score):
    """0.9968 becomes 'High risk (0.99 out of 1)'. Rounded down, so it never shows 1.00 or a higher level."""
    return f"{risk_level(score)} risk ({int(score * 100 + 1e-9) / 100:.2f} out of 1)"


def in_words(amount):
    """47336863 becomes 'USD 47.3 million'."""
    return f"USD {amount / 1e6:.1f} million" if amount >= 1e6 else usd(amount)


def svg_image(svg, width, height, description=""):
    """Show a drawing as an image, because st.html removes plain <svg> tags."""
    data = base64.b64encode(svg.encode()).decode()
    return (f'<img src="data:image/svg+xml;base64,{data}" width="{width}" height="{height}" '
            f'alt="{escape(description)}" style="display:block;max-width:none">')


# ---------- The two bars ----------

def bar_parts(flag):
    """Return (top, bottom): for each bar, the share that matches, the share that does not, and its style.

    None when the flag's numbers cannot be read, so nothing is drawn rather than something wrong.
    """
    kind = flag["flag_type"]
    values = read_detail(kind, flag["detail"])
    if values is None:
        return None
    if kind == "wrong_goods":
        share = int(values["wrong"]) / int(values["total"])
        return (1, 0, "plain"), (1 - share, share, "striped")
    if kind == "undervalued":
        share = to_number(values["declared"]) / to_number(values["paid"])
        return (1, 0, "plain"), (share, 1 - share, "plain")
    share = to_number(values["high"]) / to_number(values["price"])
    return (share, 1 - share, "plain"), (share, 0, "plain")


def bars_html(parts, height, gap):
    """Draw the two bars. Used large on an alert's own page, and small for each linked company."""
    styles = {
        "plain": f"background:{SAFFRON}",
        "striped": f"background:{STRIPES}",
    }
    bars = "".join(
        f'<span style="display:flex;height:{height}px"><span style="width:{good:.1%};background:{HARBOUR}"></span>'
        f'<span style="width:{bad:.1%};box-sizing:border-box;{styles[style] if bad else ""}"></span></span>'
        for good, bad, style in parts)
    return f'<span aria-hidden="true" style="display:flex;flex-direction:column;gap:{gap}px">{bars}</span>'


# ---------- Page parts ----------

def go_to(**changes):
    """Change what is shown. Used by every button."""
    st.session_state.update(changes)


def row_button(key, html, label, **changes):
    """A whole row that works as one button: the text, with a see-through button on top."""
    with st.container(key=key):
        st.html(html)
        st.button(label, key=f"{key}_button", on_click=go_to, kwargs=changes)


def header(alerts, watched, tables, groups, preview):
    """The dark band: navigation on every page, and one headline on the three list pages."""
    page = st.session_state.page
    with st.container(key="header"):
        opened_from = "watch" if st.session_state.alert in {item["payment_id"] for item in watched} else "alerts"
        here = {"alert": opened_from, "group": "companies"}.get(page, page)
        warning = "<b>Preview with stand-in data. Don't use these numbers.</b>" if preview else ""
        with st.container(key="top", horizontal=True, vertical_alignment="center"):
            st.html(f'<div class="brand">{svg_image(LOGO, 34, 34)}<span>TradeGuard</span></div>', width="content")
            with st.container(key="tabs", horizontal=True, width="content"):
                for name, label in [("alerts", "Alerts"), ("watch", "Watch list"), ("companies", "Linked companies")]:
                    state = "on" if name == here else "off"
                    st.button(label, key=f"tab_{state}_{name}", on_click=go_to, kwargs={"page": name})
            st.html(f'<div class="note">{warning}Synthetic data, up to {long_date(SNAPSHOT_DATE)}</div>', width="content")

        if page == "companies":
            companies = sum(len(group["tins"]) for group in groups)
            word = "group" if len(groups) == 1 else "groups"
            st.html(f"<h1>{companies} companies are linked in {len(groups)} {word}</h1>"
                    '<p class="lead">Each group shares an address, a director, a bank account or a former name. '
                    "Open a group to see how.</p>")
        if page == "watch":
            word = "payment" if len(watched) == 1 else "payments"
            st.html(f"<h1>{len(watched) or 'No'} {word} to keep an eye on</h1>"
                    '<p class="lead">Nothing has arrived yet, and there is still time for it to.</p>')
        if page == "alerts":
            paid = tables["payments"]["amount_usd"].sum()
            to_check = sum(alert["amount_usd"] for alert in alerts)
            share = to_check / paid if paid else 0
            st.html(
                f"<h1>{in_words(to_check)} in payments abroad needs a closer look</h1>"
                f'<p class="lead">That is {share:.0%} of the {in_words(paid)} paid. Start with the riskiest payments below.</p>'
                f'<div class="split"><div style="flex:{1 - share:.3f}"><i></i><span>{in_words(paid - to_check)} has no flags</span></div>'
                f'<div class="to-check" style="flex:{share:.3f}"><i></i><span>{in_words(to_check)} to check</span></div></div>')


def main_flag(alert):
    """The flag to show first: the chosen filter if there is one, else the first in FLAG_NAMES."""
    return alert["flags"].get(st.session_state.kind) or next(
        alert["flags"][kind] for kind in FLAG_NAMES if kind in alert["flags"])


def headline(flag):
    """What is wrong, in a few words."""
    kind, values = flag["flag_type"], read_detail(flag["flag_type"], flag["detail"])
    if kind == "no_arrival":
        return f"Nothing arrived in {flag['days_since_payment']:,} days"
    if values is None:
        return FLAG_NAMES[kind]
    if kind == "undervalued":
        return f"Only {to_number(values['declared']) / to_number(values['paid']):.0%} of the payment was declared"
    if kind == "overpriced":
        return f"The price is {values['times']} times the usual high"
    return "Different goods arrived"


def movement(back, back_to, what, order, current, name=""):
    """The row above an open alert or group: back, where you are, previous and next."""
    here = order.index(current) if current in order else 0
    with st.container(key="moves", horizontal=True, gap="small", vertical_alignment="center"):
        st.button(back, key="back", on_click=go_to, kwargs={"page": back_to})
        st.html(f'<p class="place">{name or what.capitalize()} {here + 1:,} of {len(order):,}</p>')
        st.button("Previous", key="previous", disabled=here == 0, on_click=go_to,
                  kwargs={what: order[max(here - 1, 0)]})
        st.button("Next", key="next", disabled=here == len(order) - 1, on_click=go_to,
                  kwargs={what: order[min(here + 1, len(order) - 1)]})


# ---------- The lists: which payment should I look at? ----------

def payment_rows(items, first_column, first_text, limit_name):
    """The table of payments: one clickable row each, and a button for more."""
    limit = st.session_state[limit_name]
    st.html(f'<div class="row heads"><span>{first_column}</span><span>Company</span><span>Amount paid</span><span>Risk</span></div>')
    for item in items[:limit]:
        row_button(
            f"row_{item['payment_id']}",
            f'<div class="row"><b>{escape(first_text(item))}</b><span>{escape(item["company"])}</span>'
            f'<b>{usd(item["amount_usd"])}</b><span>{risk_level(item["risk_score"])}</span></div>',
            f"Open {item['company']}, payment {item['payment_id']}", page="alert", alert=item["payment_id"])
    if len(items) > limit:
        st.button(f"Show {min(MORE_ALERTS, len(items) - limit)} more", key="more",
                  on_click=go_to, kwargs={limit_name: limit + MORE_ALERTS})


def problem_text(alert):
    more = len(alert["flags"]) - 1
    return headline(main_flag(alert)) + (f", and {more} more {'problem' if more == 1 else 'problems'}" if more else "")


def filter_alerts(alerts):
    kind, least = st.session_state.kind, AMOUNTS[st.session_state.amount]
    return [alert for alert in alerts
            if alert["amount_usd"] > least and (kind == "all" or kind in alert["flags"])]


def choose_amount():
    go_to(amount=st.session_state.amount_box, limit=FIRST_ALERTS)


def clear_filters():
    go_to(kind="all", amount="Any amount", amount_box="Any amount", limit=FIRST_ALERTS)


def filters(alerts):
    """One button per kind of problem, and the amount."""
    problems, amount = st.columns([6, 1.4])
    with problems, st.container(key="problem_filter"):
        st.html('<p class="filter-label">Filter by problem</p>')
        with st.container(key="problems", horizontal=True, gap="small"):
            for kind, name in {"all": "All", **FLAG_NAMES}.items():
                count = sum(kind == "all" or kind in alert["flags"] for alert in alerts)
                st.button(f"{name} ({count:,})", key=f"filter_{kind}", on_click=go_to,
                          kwargs={"kind": kind, "limit": FIRST_ALERTS},
                          type="primary" if st.session_state.kind == kind else "secondary")
    amount.selectbox("Filter by amount", list(AMOUNTS), index=list(AMOUNTS).index(st.session_state.amount),
                     key="amount_box", on_change=choose_amount)


def alerts_page(alerts):
    with st.container(key="body"):
        shown, limit = filter_alerts(alerts), st.session_state.limit
        with st.container(key="panel"):
            total = "1 alert" if len(shown) == 1 else f"{len(shown):,} alerts"
            with st.container(key="list_head"):
                st.html(f"<h2>Highest risk first</h2><p>Showing {min(limit, len(shown))} of {total}</p>")
                filters(alerts)
            if not shown:
                st.html('<div class="empty"><b>No alerts match these filters</b><p>Try a lower amount or another problem.</p></div>')
                st.button("Clear filters", key="clear", type="primary", on_click=clear_filters)
                return
            payment_rows(shown, "Problem", problem_text, "limit")


def watch_page(watched):
    """Payments with no flag yet, listed the same way as the alerts."""
    with st.container(key="body"), st.container(key="panel"):
        if not watched:
            st.html('<div class="empty"><b>Nothing to watch</b><p>Every medium or high risk payment that is still '
                    "waiting for goods is already an alert.</p></div>")
            return
        total = "1 payment" if len(watched) == 1 else f"{len(watched):,} payments"
        with st.container(key="list_head"):
            st.html(f"<h2>Highest risk first</h2><p>Showing {min(st.session_state.watch_limit, len(watched))} of {total}</p>")
        payment_rows(watched, "Waiting for goods", lambda item: f"{days_waiting(item['payment_date']):,} days so far", "watch_limit")


# ---------- One payment: what is wrong with it, or why watch it? ----------

def big_bars(alert, flag, goods):
    """The two bars at full width, with what each one stands for."""
    parts, kind = bar_parts(flag), flag["flag_type"]
    if parts is None:
        return ""
    top, bottom = ("Paid", usd(alert["amount_usd"])), ("Arrived", "")
    values = read_detail(kind, flag["detail"])
    if kind == "undervalued":
        paid, declared = to_number(values["paid"]), to_number(values["declared"])
        bottom = ("Declared at customs", f"{usd(declared)}, which is {usd(paid - declared)} less")
    elif kind == "overpriced":
        top = ("Price per kg", f"USD {values['price']}")
        bottom = ("Top of the usual range", f"USD {values['high']}")
    elif kind == "wrong_goods":
        part = "" if values["wrong"] == values["total"] else f" ({values['wrong']} of {values['total']} declarations)"
        top = (f"Paid for: {shorten(values['paid_goods'], 45)}", usd(alert["amount_usd"]))
        bottom = (f"Arrived: {shorten(values['declared_goods'], 45)}{part}", usd(sum(row["declared_value_usd"] for row in goods)))
    return (f'<div class="bars"><p><b>{escape(top[0])}</b><span>{top[1]}</span></p>{bars_html(parts, 44, 6)}'
            f"<p><b>{escape(bottom[0])}</b><span>{bottom[1]}</span></p></div>")


def comparison(alert, goods):
    """The payment next to each of its declarations, if any. Cells behind a flag are highlighted."""
    kinds = alert["flags"]
    rows = [
        ("Goods", alert["goods_description"], "goods_description", "wrong_goods"),
        ("Product code", alert["hs_code"], "hs_code", "wrong_goods"),
        ("Value", usd(alert["amount_usd"]), "declared_value_usd", "undervalued"),
        ("Weight", "", "quantity_kg", "overpriced"),
        ("Date", long_date(alert["payment_date"]), "arrival_date", None),
        ("Supplier", alert["supplier_name"], "supplier_name", None),
        ("Invoice", alert["invoice_no"], "invoice_no", None),
        ("Declaration", "", "cusdec_id", None),
        ("Match score", "", "match_score", None),
    ]
    formats = {"declared_value_usd": usd, "quantity_kg": lambda kg: f"{kg:,.0f} kg", "arrival_date": long_date,
               "match_score": lambda score: f"{score:.2f}"}
    titles = ["Arrived"] if len(goods) == 1 else [f"Arrived, part {n}" for n in range(1, len(goods) + 1)]
    if not goods:
        rows = [row for row in rows if row[1]]  # only what the payment itself says

    body = ""
    for label, paid, column, kind in rows:
        cells = ""
        for item in goods:
            value = formats.get(column, str)(item[column]) if item[column] != "" else "Blank"
            # In a mixed delivery, only the parts with other goods are highlighted.
            same = column == "hs_code" and item["hs_code"] == alert["hs_code"]
            differs = kind in kinds and not same
            cells += f'<td class="{"differs" if differs else ""}">{escape(value)}</td>'
        body += f'<tr><th scope="row">{label}</th><td>{escape(paid)}</td>{cells}</tr>'
    heads = "".join(f'<th scope="col">{title}</th>' for title in ["", "Paid for", *titles])
    head = f"<thead><tr>{heads}</tr></thead>" if goods else ""  # one column needs no heading
    width = 130 + 195 * (1 + len(titles))
    note = f"<p>The goods arrived in {len(goods)} parts. Scroll sideways to see them all.</p>" if len(goods) > 2 else ""
    return f'<div class="parts">{note}</div><div class="scroll"><table style="min-width:{width}px">{head}<tbody>{body}</tbody></table></div>'


def alert_page(alerts, watched, tables, groups):
    """One payment. The page is the same for the watch list, where there are no flags to show."""
    alert = next(alert for alert in alerts + watched if alert["payment_id"] == st.session_state.alert)
    matches = tables["matches"]
    goods = matches[matches["payment_id"] == alert["payment_id"]].merge(
        tables["declarations"], on="cusdec_id").sort_values("arrival_date").to_dict("records")
    group = next((group for group in groups if alert["importer_tin"] in group["tins"]), None)

    with st.container(key="body"):
        if alert["flags"]:
            order = [item["payment_id"] for item in filter_alerts(alerts)]
            movement("Back to all alerts", "alerts", "alert", order, alert["payment_id"])
        else:
            order = [item["payment_id"] for item in watched]
            movement("Back to the watch list", "watch", "alert", order, alert["payment_id"], name="Payment")
        with st.container(key="detail"):
            company = f'<p class="quiet">{escape(alert["company"])}, payment {escape(alert["payment_id"])}</p>'
            if alert["flags"]:
                heading = "Why it was flagged"
                first = main_flag(alert)
                others = [alert["flags"][kind] for kind in FLAG_NAMES
                          if kind in alert["flags"] and kind != first["flag_type"]]
                title = headline(first)
                if first["flag_type"] == "no_arrival":  # no bars here, so the amount goes in the title
                    title = f"{usd(alert['amount_usd'])} paid, {title[0].lower()}{title[1:]}"
                html = f"{company}<h1>{escape(title)}</h1>{big_bars(alert, first, goods)}"
                for flag in others:
                    html += f"<h2>{escape(headline(flag))}</h2>{big_bars(alert, flag, goods)}"
                st.html(html)
            else:
                heading = "Why to watch it"
                days = days_waiting(alert["payment_date"])
                st.html(f"{company}<h1>{usd(alert['amount_usd'])} paid, nothing arrived in {days:,} days so far</h1>")

            why = f'<h2>{heading}</h2><p class="reason">{sentence_html(alert["reason"])}</p>'
            if alert["flags"]:
                why += (f'<p class="quiet">{risk_text(alert["risk_score"])}. '
                        "This is a reason to check, not proof of fraud.</p>")
            if group:
                left, right = st.columns([2.6, 1], gap="large")
                left.html(why)
                with right, st.container(key="linked"):
                    size = len(group["tins"])
                    st.html(f"<h3>Linked companies</h3><p>This importer is one of {size} companies that share details.</p>")
                    st.button(f"See all {size} companies", key="to_group", type="primary", width="stretch", on_click=go_to,
                              kwargs={"page": "group", "group": group["id"], "from_alert": True})
            else:
                st.html(why)
            st.html(f"<h2>{'Compare the records' if goods else 'What was paid for'}</h2>{comparison(alert, goods)}")


# ---------- Linked companies ----------

@st.cache_data(show_spinner=False)
def build_groups(_tables, file_times):
    """Return the groups of linked companies from company_links.csv, largest flagged amount first."""
    payments = _tables["payments"]
    flagged = payments["payment_id"].isin(_tables["flags"]["payment_id"])
    paid = payments.groupby("importer_tin")["amount_usd"].agg(["sum", "size"])
    to_check = payments[flagged].groupby("importer_tin")["amount_usd"].agg(["sum", "size"])
    companies = _tables["companies"].set_index("tin").to_dict("index")

    groups = []
    linked = _tables["links"][_tables["links"]["cluster_size"] >= 2]
    for cluster_id, rows in linked.groupby("cluster_id"):
        members = [{
            "tin": tin, **companies[tin],
            "paid": paid["sum"].get(tin, 0), "payments": paid["size"].get(tin, 0),
            "to_check": to_check["sum"].get(tin, 0), "alerts": to_check["size"].get(tin, 0),
        } for tin in rows["tin"] if tin in companies]
        address, count = Counter(member["address"] for member in members).most_common(1)[0]
        groups.append({
            "id": cluster_id, "tins": [member["tin"] for member in members], "members": members,
            "name": address if count > 1 else f"Group {cluster_id}",
            "reasons": link_words(" ".join(rows["link_reasons"])),
            "to_check": sum(member["to_check"] for member in members),
            "alerts": sum(member["alerts"] for member in members),
            "payments": sum(member["payments"] for member in members),
        })
    return sorted(groups, key=lambda group: -group["to_check"])


def network_html(members):
    """Draw one row per company and one column per detail. A line joins companies that share a value."""
    row_height, column_width = 76, 96
    # Details are cleaned as in network.py, so "Rd." and "Road" count as the same detail.
    columns = [("Address", lambda m: {network.clean_address(m["address"])}),
               ("Director", lambda m: network.clean_list(m["directors"], network.clean_director)),
               ("Bank account", lambda m: {network.clean_account(m["bank_account"])}),
               # A renamed company links to any company that has, or once had, the same name.
               ("Former name", lambda m: network.clean_list(m["previous_names"], network.clean_company_name)
                | {network.clean_company_name(m["company_name"])})]
    drawing, heads = "", ""
    for number, (title, values_of) in enumerate(columns):
        heads += f'<span style="width:{column_width}px">{title}</span>'
        holders = {}
        for row, member in enumerate(members):
            for value in values_of(member) - {None}:
                if title == "Address":  # an address may also differ by a small typo
                    value = next((known for known in holders if network.same_address(known, value)), value)
                holders.setdefault(value, []).append(row)
        shared = sorted(rows for rows in holders.values() if len(rows) > 1)
        for lane, rows in enumerate(shared):
            # Different shared values in one column get their own line, side by side.
            x = column_width * (number + (lane + 1) / (len(shared) + 1))
            y = [row_height * (row + 0.5) for row in rows]
            drawing += f'<line x1="{x}" x2="{x}" y1="{y[0]}" y2="{y[-1]}" stroke="{TIDE}" stroke-width="4"/>'
            drawing += "".join(f'<circle cx="{x}" cy="{at}" r="9" fill="{TIDE}"/>' for at in y)

    width, height = column_width * len(columns), row_height * len(members)
    rules = "".join(f'<line x1="0" x2="{width}" y1="{row_height * n + .5}" y2="{row_height * n + .5}" stroke="{LINE}"/>'
                    for n in range(len(members)))
    biggest = max(member["paid"] for member in members) or 1
    names, amounts = "", ""
    for member in members:
        registered = f"Registered {long_date(member['registration_date'])}" if member["registration_date"] else ""
        names += f'<div class="cell"><b>{escape(member["company_name"])}</b><small>{registered}</small></div>'
        share = member["to_check"] / member["paid"] if member["paid"] else 0
        bars = bars_html(((1, 0, "plain"), (1 - share, share, "plain")), 9, 3)
        amounts += (f'<div class="cell"><div style="width:{member["paid"] / biggest:.1%}">{bars}</div>'
                    f"<small>{usd(member['to_check'])} to check</small></div>")
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{rules}{drawing}</svg>'
    lines = svg_image(svg, width, height, "Lines join companies that share the same detail")
    return (
        '<div class="scroll"><div class="network">'
        f'<div class="names"><div class="head">Company</div>{names}</div>'
        f'<div><div class="head middle">{heads}</div>{lines}</div>'
        f'<div class="amounts"><div class="head">Paid, and to check</div>{amounts}</div></div></div>')


def companies_page(groups):
    """Every group in one list, the same way as the alerts."""
    with st.container(key="body"), st.container(key="panel"):
        if not groups:
            st.html('<div class="empty"><b>No linked companies</b><p>No companies in this data share a detail.</p></div>')
            return
        total = "1 group" if len(groups) == 1 else f"{len(groups)} groups"
        with st.container(key="list_head"):
            st.html(f"<h2>Largest amount to check first</h2><p>{total}</p>")
        st.html('<div class="row heads"><span>Group</span><span>Companies</span><span>To check</span><span>Flagged payments</span></div>')
        for group in groups:
            row_button(
                f"row_group_{group['id']}",
                f'<div class="row"><b>{escape(group["name"])}</b><span>{len(group["members"])} companies</span>'
                f'<b>{usd(group["to_check"])}</b><span>{group["alerts"]} of {group["payments"]}</span></div>',
                f"Open {group['name']}", page="group", group=group["id"], from_alert=False)


def group_page(groups):
    group = next(group for group in groups if group["id"] == st.session_state.group)
    with st.container(key="body"):
        back = ("Back to the payment", "alert") if st.session_state.from_alert else ("Back to all groups", "companies")
        movement(*back, "group", [group["id"] for group in groups], group["id"])
        with st.container(key="detail"):
            text = (f"{group['alerts']} of the {group['payments']} payments made by these companies are flagged, "
                    f"worth {usd(group['to_check'])}.")
            if group["reasons"]:
                text += f" The companies are linked by {join_words(group['reasons'])}."
            st.html(
                f'<p class="quiet">{len(group["members"])} linked companies</p><h1>{escape(group["name"])}</h1>'
                f'<p class="reason">{sentence_html(text)}</p>{network_html(group["members"])}'
                '<p class="quiet">A line joins companies that share the same detail. This can be innocent, such as a '
                "family business, so check it alongside the payments.</p>")


# ---------- Style ----------

CSS = f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&display=swap');
.stApp, .stApp button, .stApp input, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp div[data-baseweb] {{
  font-family:Archivo,'Helvetica Neue',Arial,sans-serif}}
.stApp {{font-variant-numeric:tabular-nums}}
[data-testid="stHeader"] {{display:none}}
[data-testid="stMainBlockContainer"] {{padding:0;max-width:none}}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{gap:0}}
.stApp h1, .stApp h2, .stApp h3, .stApp p {{margin:0;padding:0}}
.stApp small {{display:block;font-size:14px;color:{SLATE};font-weight:400}}
.stApp b {{font-weight:650}}

.st-key-header, .st-key-body {{padding-left:clamp(16px,3vw,48px);padding-right:clamp(16px,3vw,48px)}}
.st-key-header {{background:{HARBOUR};padding-top:14px;padding-bottom:14px;gap:14px}}
.st-key-header:has(h1) {{padding-bottom:28px}}
.st-key-header * {{color:#EDF3F3}}
.st-key-header h1 {{font-size:clamp(25px,2.7vw,36px);line-height:1.15;font-weight:600;font-stretch:108%;
  letter-spacing:-.02em;padding:10px 0 6px;text-wrap:balance}}
.brand {{display:flex;align-items:center;gap:12px;font-size:21px;font-weight:650;font-stretch:112%}}
.note {{text-align:right;font-size:14px;color:#C5DADD !important}}
.note b {{display:block;color:{SAFFRON} !important}}
.lead {{font-size:18px;color:#C5DADD !important}}
.st-key-top {{gap:12px 36px}}
.st-key-top > :last-child {{margin-left:auto}}
.st-key-tabs {{gap:6px}}
.st-key-header .st-key-tabs .stButton button {{min-height:40px;padding:0 16px;border-radius:8px;border:0;background:transparent;white-space:nowrap}}
.st-key-tabs button * {{font-weight:550}}
.st-key-header .st-key-tabs .stButton button:hover {{background:#285660}}
.st-key-header .st-key-tabs [class*="st-key-tab_on"] .stButton button {{background:#EDF3F3}}
.st-key-tabs [class*="st-key-tab_on"] button * {{color:{HARBOUR}}}
.split {{display:flex;gap:6px;padding-top:20px}}
.split i {{display:block;height:16px;background:#EDF3F3}}
.split span {{display:block;padding-top:6px;font-size:15px;white-space:nowrap}}
.split .to-check i {{background:{SAFFRON}}}
.split .to-check {{min-width:max-content}}
.split .to-check span {{font-weight:650;color:{SAFFRON} !important}}

.st-key-body {{padding-top:22px;padding-bottom:48px;gap:18px}}
.st-key-panel, .st-key-detail {{background:#fff;border-radius:4px}}
.st-key-panel {{padding:20px 0 0;gap:0}}
.st-key-panel .st-key-more, .st-key-panel .st-key-clear {{padding:16px 24px 20px}}
.st-key-list_head {{padding:0 24px 18px;gap:16px}}
.stApp .filter-label, .st-key-list_head [data-testid="stWidgetLabel"] p {{font-size:14px;line-height:1.5;color:{SLATE}}}
.st-key-problem_filter {{gap:6px}}
.st-key-problems {{gap:8px}}
.st-key-problems button {{border-radius:22px;padding:0 14px;min-height:40px;white-space:nowrap}}
.st-key-problems button[kind="secondary"] {{background:#fff;border-color:#9FB6BA}}
.st-key-problems button[kind="secondary"]:hover {{background:#EDF3F3;border-color:{TIDE}}}
.st-key-list_head h2 {{font-size:22px;font-weight:650}}
.st-key-list_head h2 + p {{color:{SLATE};font-size:15px}}
.empty {{padding:4px 24px 0}}
.empty h2 {{font-size:22px;font-weight:650}}
.st-key-moves .stHtml, .st-key-moves [data-testid="stElementContainer"]:has(.place) {{flex:1}}
.place {{text-align:right;color:{SLATE};padding-right:8px !important}}
.st-key-detail {{padding:clamp(20px,3vw,40px);gap:22px}}
.st-key-detail h1 {{font-size:clamp(26px,3vw,38px);line-height:1.15;font-weight:650;font-stretch:108%;
  letter-spacing:-.02em;padding:4px 0 0;text-wrap:balance}}
.st-key-detail h2 {{font-size:22px;line-height:1.25;font-weight:650;padding-top:28px}}
.st-key-detail h2:first-child {{padding-top:0}}
.stApp h3 {{font-size:17px;font-weight:650}}
.quiet {{color:{SLATE}}}
.reason {{font-size:18px;line-height:1.55;max-width:44em;text-wrap:pretty}}
.stApp :is(h1, h2) + .reason {{padding-top:8px}}
.stApp .reason + .quiet {{padding-top:8px}}
.stButton button {{min-height:44px}}
.stButton button:not(.st-key-problems button) {{border-radius:4px}}

/* A row with a see-through button on top of it. */
[class*="st-key-row_"] {{position:relative;gap:0}}
[class*="st-key-row_"] [data-testid="stElementContainer"]:has(.stButton) {{position:absolute;inset:0;width:100%}}
[class*="_button"] .stButton, [class*="_button"] .stButton button {{height:100%;width:100%;padding:0}}
[class*="st-key-row_"] button {{background:transparent !important;border:0;overflow:hidden}}
[class*="st-key-row_"] :is(button, button *) {{color:transparent !important}}
.stApp button:focus-visible {{outline:3px solid {SAFFRON};outline-offset:-3px;box-shadow:none}}
.row {{display:grid;grid-template-columns:2.4fr 1.4fr 1fr .8fr 12px;align-items:center;gap:20px;min-height:64px;
  padding:12px 24px;box-sizing:border-box;border-top:1px solid {LINE}}}
.row::after {{content:"";width:9px;height:9px;border-top:2px solid {SLATE};border-right:2px solid {SLATE};transform:rotate(45deg)}}
.row > :nth-child(n+3) {{text-align:right}}
.heads {{min-height:0;padding-top:8px;padding-bottom:8px;font-size:14px;color:{SLATE}}}
.heads::after {{border-color:transparent}}
[class*="st-key-row_"]:hover .row {{background:#F5F9F9}}
@media (max-width:640px) {{
  .split span {{white-space:normal}}
  .split .to-check {{min-width:104px}}
  .heads {{display:none}}
  .row {{grid-template-columns:1fr auto 12px;gap:2px 12px}}
  .row::after {{grid-area:1/3/3/4}}
  .row > :nth-child(1) {{grid-area:1/1}} .row > :nth-child(2) {{grid-area:2/1}}
  .row > :nth-child(3) {{grid-area:1/2}} .row > :nth-child(4) {{grid-area:2/2}}
}}

.bars {{padding-top:24px}}
.bars p {{display:flex;justify-content:space-between;gap:16px;padding:6px 0}}
.st-key-linked {{background:#EDF3F3;border-radius:4px;padding:18px 20px 20px;gap:12px}}
.parts p {{padding-top:6px;color:{SLATE}}}
.scroll {{overflow-x:auto;padding-top:12px}}
.scroll table {{border-collapse:separate;border-spacing:0;width:100%;table-layout:fixed}}
.scroll th, .scroll td {{text-align:left;vertical-align:top;font-weight:400;padding:10px 12px;border:0;
  border-top:1px solid {LINE};overflow-wrap:anywhere}}
.scroll tbody:first-child tr:first-child > * {{border-top:0}}
.scroll thead th {{font-weight:650}}
.scroll th:first-child {{width:142px;padding-left:0;color:{SLATE}}}
.scroll td.differs {{background:{PALE};font-weight:650}}
.network {{display:flex;min-width:760px;padding:22px 0 16px}}
.names {{flex:1 1 190px}} .amounts {{flex:1 1 190px;padding-left:16px}}
.head {{height:44px;display:flex;align-items:center;font-weight:650}}
.middle span {{text-align:center;font-size:14px;font-weight:400}}
.cell {{height:76px;box-sizing:border-box;border-top:1px solid {LINE};display:flex;flex-direction:column;
  justify-content:center;gap:3px}}
</style>"""


def main():
    parser = argparse.ArgumentParser(description="TradeGuard dashboard")
    parser.add_argument("--input", default="data", help="folder with the input CSVs")
    parser.add_argument("--outputs", default="outputs", help="folder with the pipeline's output CSVs")
    parser.add_argument("--preview", action="store_true", help="show a notice that stand-in data is in use")
    args, _ = parser.parse_known_args()

    st.set_page_config(page_title="TradeGuard", layout="wide")
    st.html(CSS)
    defaults = {"page": "alerts", "kind": "all", "amount": "Any amount", "limit": FIRST_ALERTS,
                "watch_limit": FIRST_ALERTS, "alert": None, "group": None, "from_alert": False}
    for name, value in defaults.items():
        st.session_state.setdefault(name, value)

    files = needed_files(args.input, args.outputs)
    missing = [str(file) for file in files if not file.exists()]
    if missing:
        with st.container(key="body"):
            st.html(f'<h2>The dashboard has nothing to show yet</h2><p class="reason">Missing: {escape(", ".join(missing))}</p>')
            st.html("<p>Run the pipeline first, then reload this page:</p>")
            st.code(f"python src/run_pipeline.py --input {args.input} --outputs {args.outputs}", language="bash")
            st.html("<p>If the pipeline skips a module, that module is not built yet.</p>")
        return

    file_times = tuple(file.stat().st_mtime_ns for file in files)
    tables = load_tables(args.input, args.outputs, file_times)
    explained, groups = build_alerts(tables, file_times), build_groups(tables, file_times)
    alerts = [item for item in explained if item["flags"]]
    watched = [item for item in explained if not item["flags"]]
    if st.session_state.alert not in {item["payment_id"] for item in explained}:
        st.session_state.alert = None  # the data changed while the page was open
        if st.session_state.page == "alert" or st.session_state.from_alert:
            go_to(page="alerts", from_alert=False)
    if st.session_state.page == "group" and st.session_state.group not in {group["id"] for group in groups}:
        st.session_state.page = "companies"
    header(alerts, watched, tables, groups, args.preview)
    if st.session_state.page == "companies":
        companies_page(groups)
    elif st.session_state.page == "group":
        group_page(groups)
    elif st.session_state.page == "alert":
        alert_page(alerts, watched, tables, groups)
    elif st.session_state.page == "watch":
        watch_page(watched)
    else:
        alerts_page(alerts)
    # Start each new screen at the top, not where the last one was scrolled to.
    st.html(f"<script>/* {st.session_state.page} {st.session_state.alert} {st.session_state.group} */"
            "document.querySelector('[data-testid=stMain]').scrollTo(0, 0)</script>", unsafe_allow_javascript=True)


if __name__ == "__main__":
    main()
