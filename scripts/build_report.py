"""Fill the report template with measured numbers, then write REPORT.md and REPORT.docx."""
import csv
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import experiments  # noqa: E402
from tlsim import SimConfig, checksum, mux, simulate  # noqa: E402

DOCS = ROOT / "docs"
SHORT = {"UDP": "udp", "RDT 3.0": "rdt", "Go-Back-N": "gbn", "Selective Repeat": "sr", "TCP": "tcp"}


def results_values():
    with open(ROOT / "results" / "results.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    v = {}
    for r in rows:
        k = f"{r['scenario']}.{SHORT[r['protocol']]}."
        v[k + "time"] = f"{float(r['completion_ms']):,.0f}"
        v[k + "retx"] = f"{float(r['retransmissions']):g}"
        v[k + "ovf"] = f"{float(r['overflow']):g}"
        v[k + "buf"] = f"{float(r['buffer_drops']):g}"
        v[k + "eff"] = f"{float(r['efficiency']):.0%}"
        v[k + "deliv"] = f"{float(r['delivery_ratio']):.0%}"
        v[k + "raw"] = float(r["completion_ms"])
    v["ratio_A"] = f"{v['A.rdt.raw'] / v['A.gbn.raw']:.0f}"
    numeric = [{k: (float(x) if re.fullmatch(r"[\d.]+", x) else x) for k, x in r.items()} for r in rows]
    v["results_table"] = experiments.table_text(numeric)
    v["stalls"] = sum(w.event == "stall" for w in experiments.rwnd_run().windows)
    for p in ("gbn", "sr"):
        m = simulate(p, SimConfig(**experiments.TIMELINE)).metrics
        v[f"{p}_retx"], v[f"{p}_time"] = m.retransmissions, f"{m.completion_ms:.0f}"
    v["test_count"] = unittest.defaultTestLoader.discover(str(ROOT), top_level_dir=str(ROOT)).countTestCases()
    return v


def test_table():
    """Run every case now and report what really happened."""
    harsh = dict(loss=0.2, corrupt=0.1, ack_loss=0.2)
    rows = []

    def case(name, expected, actual, ok, evidence=""):
        rows.append((len(rows) + 1, name, expected, actual, "Pass" if ok else "FAIL", evidence))

    text = checksum.demo()
    verdicts = re.findall(r"verdict\s+: (\w+)", text)
    case("Checksum: clean, one flipped bit, two offsetting errors", "ACCEPT, DROP, ACCEPT",
         ", ".join(verdicts), verdicts == ["ACCEPT", "DROP", "ACCEPT"], "@checksum")
    udp, tcp, _ = mux.run_demo()
    u, t = len({id(s) for *_, s in udp}), len({id(s) for *_, s in tcp})
    case("Three clients send to port 80", "1 UDP socket, 3 TCP sockets", f"{u} UDP, {t} TCP", (u, t) == (1, 3), "@mux")
    m = simulate("udp", SimConfig(loss=0.2, seed=3)).metrics
    case("UDP with 20% loss", "data missing, no retransmission",
         f"{m.delivery_ratio:.0%} delivered, {m.retransmissions} resent", not m.intact and not m.retransmissions)
    r = simulate("rdt2.0", SimConfig(size=5000, corrupt=0, ack_corrupt=0.3))
    case("RDT 2.0 with damaged ACKs", "duplicated data", f"{len(r.received)} bytes received, {len(r.sent)} sent",
         len(r.received) > len(r.sent), "@rdt20")
    good = sum(simulate(p, SimConfig(corrupt=0.3, seed=s)).metrics.intact for p in ("rdt2.1", "rdt2.2") for s in range(1, 11))
    case("RDT 2.1 and 2.2 with 30% corruption, 20 runs", "20 intact", f"{good} intact", good == 20)
    r = simulate("rdt2.2", SimConfig(loss=0.3))
    case("RDT 2.2 with packet loss", "stalls, no timer", "stalled" if r.notes else "finished", bool(r.notes))
    for p, name, ev in (("rdt3.0", "RDT 3.0", "@rdt30"), ("gbn", "Go-Back-N", "@gbn"), ("sr", "Selective Repeat", "@sr"),
                        ("tcp", "TCP", "")):
        good = sum(simulate(p, SimConfig(seed=s, **harsh)).metrics.intact for s in range(1, 21))
        case(f"{name}: 20% loss, 10% corruption, 20% ACK loss, 20 runs", "20 byte-exact files", f"{good} byte-exact",
             good == 20, ev)
    h = {t: s for _, t, s in simulate("tcp", SimConfig()).headers}
    a, b, c = h["SYN"], h["SYN+ACK"], h["ACK (handshake)"]
    ok = b.ack == a.seq + 1 and c.ack == b.seq + 1
    case("TCP handshake numbers", "each side acknowledges ISN + 1", f"SYN {a.seq}, ACK {b.ack}; SYN {b.seq}, ACK {c.ack}", ok, "@tcp")
    r = simulate("tcp", SimConfig(rcv_buffer=3000, read_rate=5))
    ev = [w.event for w in r.windows]
    case("TCP with slow reader", "stall at rwnd = 0, then resume, no drops",
         f"{ev.count('stall')} stalls, {ev.count('resume')} resumes, {r.metrics.buffer_drops} drops",
         ev.count("stall") > 0 and ev.count("resume") > 0 and not r.metrics.buffer_drops, "@flow")
    r = simulate("tcp", SimConfig(size=60000, ssthresh=64, bandwidth=1000))
    g = [int(max(w.cwnd for w in r.windows if w.time < 100 * (k + 1) + 50) / 1000) for k in range(5)]
    case("TCP slow start, cwnd per round trip", "1, 2, 4, 8, 16", ", ".join(map(str, g)), g == [1, 2, 4, 8, 16], "@tcp")
    if any(row[4] == "FAIL" for row in rows):
        sys.exit("A documented test case failed:\n" + "\n".join(map(str, rows)))
    head = "| No. | Test case | Expected | Actual | Result | Evidence |\n|---|---|---|---|---|---|\n"
    return head + "\n".join("| " + " | ".join(map(str, row)) + " |" for row in rows)


def fill_template():
    text = (ROOT / "scripts" / "report_template.md").read_text(encoding="utf-8")
    values = results_values()
    values["test_table"] = test_table()
    text = re.sub(r"<<([\w.]+)>>", lambda m: m[0] if m[1] == "pagebreak" else str(values[m[1]]), text)
    # number figures in order of appearance and resolve @references
    ids = re.findall(r"\{#(\w+)\}", text)
    number = {k: i + 1 for i, k in enumerate(ids)}
    text = re.sub(r"!\[(.*?)\]\((.*?)\)\{#(\w+)\}", lambda m: f"![Figure {number[m[3]]}. {m[1]}]({m[2]})", text)
    return re.sub(r"(?<![\w.])@(\w+)", lambda m: f"Figure {number[m[1]]}", text)


def write_docx(text, path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    from PIL import Image

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    width, max_height = Cm(16.6), Cm(21.5)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.styles["Normal"].paragraph_format.space_after = Pt(6)
    for n in (1, 2, 3):
        st = doc.styles[f"Heading {n}"]
        st.font.color.rgb = RGBColor(0x17, 0x57, 0xAC)
        st.font.name = "Calibri"
    doc.core_properties.title = "Transport Layer Protocol Simulator and Network Communication Analyzer"
    doc.core_properties.author = "Abdul Ahad, Hamdan Rabbani, Abdul Moiz"

    def field(par, code, placeholder=""):
        for kind, content in (("begin", None), (None, code), ("separate", None), ("text", placeholder), ("end", None)):
            run = par.add_run()
            if kind == "text":
                run.text = content
            elif kind:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), kind)
                run._r.append(el)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = content
                run._r.append(el)

    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    foot.add_run("COMP-232 Transport Layer CCP | Page ")
    field(foot, "PAGE", "1")

    def inline(par, s, size=None):
        for part in re.split(r"(\*\*.+?\*\*|`.+?`|\*.+?\*)", s):
            if not part:
                continue
            if part.startswith("**"):
                run = par.add_run(part[2:-2])
                run.bold = True
            elif part.startswith("`"):
                run = par.add_run(part[1:-1])
                run.font.name = "Consolas"
            elif part.startswith("*") and len(part) > 2:
                run = par.add_run(part[1:-1])
                run.italic = True
            else:
                run = par.add_run(part)
            if size:
                run.font.size = Pt(size)

    def shade(cell, color):
        el = OxmlElement("w:shd")
        el.set(qn("w:val"), "clear")
        el.set(qn("w:fill"), color)
        cell._tc.get_or_add_tcPr().append(el)

    def table(lines):
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
        rows = [rows[0]] + rows[2:]
        t = doc.add_table(len(rows), len(rows[0]), style="Table Grid")
        size = 8.5 if len(rows[0]) > 4 else 10
        # column widths follow the content, within limits
        weight = [min(34, max(max(len(w) for r in rows for w in r[c].split()) + 3,
                              max(len(r[c]) for r in rows) * 0.55)) for c in range(len(rows[0]))]
        t.autofit = False
        for i, row in enumerate(rows):
            tr = t.rows[i]._tr.get_or_add_trPr()
            tr.append(OxmlElement("w:cantSplit"))
            if i == 0:
                tr.append(OxmlElement("w:tblHeader"))
            for c, value in enumerate(row):
                cell = t.cell(i, c)
                cell.width = int(width * weight[c] / sum(weight))
                par = cell.paragraphs[0]
                par.paragraph_format.space_after = Pt(1)
                # keep short tables on one page, and never leave a header alone
                par.paragraph_format.keep_with_next = i < (len(rows) - 1 if len(rows) <= 12 else 2)
                inline(par, f"**{value}**" if i == 0 else value, size)
                if i == 0:
                    shade(cell, "DCE9F8")
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    lines, i, first_page = text.splitlines(), 0, True
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            j = i + 1
            while not lines[j].startswith("```"):
                j += 1
            par = doc.add_paragraph()
            par.paragraph_format.keep_together = True
            par.paragraph_format.left_indent = Cm(0.5)
            run = par.add_run("\n".join(lines[i + 1:j]))
            run.font.name, run.font.size = "Consolas", Pt(8.5)
            i = j
        elif ln.startswith("|"):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            table(lines[i:j])
            i = j - 1
        elif ln == "<<pagebreak>>":
            first_page = False
            doc.add_page_break()
            par = doc.add_paragraph()
            run = par.add_run("Contents")
            run.bold, run.font.size = True, Pt(16)
            field(doc.add_paragraph(), 'TOC \\o "1-1" \\h \\z \\u', "Right-click and choose Update Field to build the contents list.")
            doc.add_page_break()
        elif ln.startswith("!["):
            caption, src = re.match(r"!\[(.*?)\]\((.*?)\)", ln).groups()
            file = (DOCS / src).resolve()
            par = doc.add_paragraph()
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            par.paragraph_format.keep_with_next = True
            w, h = Image.open(file).size
            if h / w * width > max_height:
                par.add_run().add_picture(str(file), height=max_height)
            else:
                par.add_run().add_picture(str(file), width=width)
            cap = doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = cap.add_run(caption)
            run.italic, run.font.size = True, Pt(9.5)
        elif m := re.match(r"(#+) (.*)", ln):
            if len(m[1]) == 1:
                for _ in range(3):
                    doc.add_paragraph()
                par = doc.add_paragraph()
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = par.add_run(m[2])
                run.bold, run.font.size, run.font.color.rgb = True, Pt(22), RGBColor(0x17, 0x57, 0xAC)
            else:
                doc.add_heading(m[2], len(m[1]) - 1)
        elif m := re.match(r"(-|\d+\.) (.*)", ln):
            inline(doc.add_paragraph(style="List Bullet" if m[1] == "-" else "List Number"), m[2])
        elif ln.strip():
            par = doc.add_paragraph()
            inline(par, ln, 13 if first_page else None)
            if first_page:
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        i += 1
    doc.save(path)


if __name__ == "__main__":
    report = fill_template()
    (DOCS / "REPORT.md").write_text(report.replace("<<pagebreak>>", "---"), encoding="utf-8")
    write_docx(report, DOCS / "REPORT.docx")
    print(f"docs/REPORT.md and docs/REPORT.docx written, {report.count('![Figure')} figures")
