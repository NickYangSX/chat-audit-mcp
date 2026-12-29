"""生成一份模拟 STM32 串口采集日志，用于测试证据完整性闸门。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / "serial_log.csv"
OUT_CORRUPT = BASE / "serial_log_corrupt.csv"
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
INTERVAL = timedelta(seconds=10)
COUNT = 360  # 00:00:00 ~ 00:59:50，覆盖 [00:00, 01:00)

# 模拟 00:20:00 ~ 00:24:50 断电，丢失 seq 120..149
POWER_OUTAGE = set(range(120, 150))
# 模拟一条可恢复时间戳的乱码帧，以及一条时间戳无法恢复的帧
CORRUPT_WITH_TS = "BAD,2026-01-01T00:30:00Z,NaN"
CORRUPT_NO_TS = "??GARBAGE_FRAME??"
INSERT_AFTER_SEQ = {180: CORRUPT_WITH_TS, 250: CORRUPT_NO_TS}

base_lines = [
    "# STM32_UART_CAPTURE device=NODE-01 interval=10s",
    "# declared_range=2026-01-01T00:00:00Z/2026-01-01T01:00:00Z",
    "seq,utc,value",
]

for seq in range(COUNT):
    if seq not in POWER_OUTAGE:
        ts = (START + seq * INTERVAL).strftime("%Y-%m-%dT%H:%M:%SZ")
        value = round(20.0 + (seq % 40) * 0.5, 2)
        base_lines.append(f"{seq},{ts},{value}")
    if seq in INSERT_AFTER_SEQ and seq != 250:
        base_lines.append(INSERT_AFTER_SEQ[seq])

with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(base_lines) + "\n")

corrupt_lines = list(base_lines)
pos = next(i for i, line in enumerate(corrupt_lines) if line.startswith("250,"))
corrupt_lines.insert(pos + 1, CORRUPT_NO_TS)
with open(OUT_CORRUPT, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(corrupt_lines) + "\n")

print(f"written {OUT}: {len(base_lines)} lines, {COUNT - len(POWER_OUTAGE)} valid frames, "
      f"{len(POWER_OUTAGE)} missing frames (power outage), 1 recoverable corrupted line")
print(f"written {OUT_CORRUPT}: adds 1 unlocatable corrupted line (no timestamp)")
