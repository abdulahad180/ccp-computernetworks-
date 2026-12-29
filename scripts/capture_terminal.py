"""Run real commands and render their unedited console output as PNG images."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plotting import plt  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
COMMANDS = {
    "term_checksum": "python main.py --demo checksum",
    "term_mux": "python main.py --demo mux",
    "term_rdt20_flaw": "python main.py --protocol rdt2.0 --size 5000 --ack-corrupt 0.3 --seed 1",
    "term_rdt30": "python main.py --protocol rdt3.0 --size 6000 --loss 0.2 --ack-loss 0.2 --seed 2",
    "term_gbn": "python main.py --protocol gbn --size 8000 --loss 0.15 --ack-loss 0.1 --delay 40 --window 4 --seed 12 --rows 44",
    "term_sr": "python main.py --protocol sr --size 8000 --loss 0.15 --ack-loss 0.1 --delay 40 --window 4 --seed 12",
    "term_tcp": "python main.py --protocol tcp --size 15000 --seed 1 --rows 40",
    "term_flow": "python main.py --protocol tcp --size 8000 --rcv-buffer 2000 --read-rate 5 --no-headers --rows 50",
    "term_compare": "python main.py --demo compare --loss 0.1 --corrupt 0.05 --ack-loss 0.1 --window 4 --seed 1",
    "term_unittest": "python -m unittest -v",
}


def run(command):
    args = command.split()
    args[0] = sys.executable
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return (p.stdout + p.stderr).rstrip(), p.returncode


def render(name, command, text):
    lines = [f"PS> {command}", ""] + text.splitlines()
    cols = max(90, max(map(len, lines)))
    size = 9
    fig = plt.figure(figsize=((cols + 4) * size * 0.602 / 72, (len(lines) + 2) * size * 1.3 / 72),
                     facecolor="#14181f")
    step = 1 / (len(lines) + 2)
    for i, line in enumerate(lines):
        fig.text(2 / (cols + 4), 1 - (i + 1.5) * step, line.replace("$", r"\$"), family="DejaVu Sans Mono",
                 fontsize=size, va="center", color="#6fc3ff" if i == 0 else "#e4e8ee")
    fig.savefig(OUT / f"{name}.png", dpi=150, facecolor=fig.get_facecolor(), bbox_inches=None)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, COMMANDS.values()))
    for (name, command), (text, code) in zip(COMMANDS.items(), results):
        render(name, command, text)
        print(f"{name}.png  exit code {code}, {len(text.splitlines())} lines")
        if code:
            sys.exit(f"command failed: {command}\n{text[-800:]}")
