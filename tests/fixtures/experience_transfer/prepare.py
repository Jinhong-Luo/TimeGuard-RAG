"""从项目已有的公开年报取表。唯一输入为 PDF 目录，输出不含参考答案。"""
import argparse
import json
from pathlib import Path
import subprocess


def page(folder, name, number):
    raw = subprocess.check_output(["pdftotext", "-layout", "-f", str(number), "-l", str(number),
                                   str(folder / name), "-"]).decode()
    return [" ".join(line.split()) for line in raw.splitlines() if line.strip()]


def section(lines, start, stop):
    i, = [i for i, line in enumerate(lines) if start in line]
    j = next(j for j in range(i + 1, len(lines)) if stop in lines[j])
    return lines[i:j]


def source(name, page_no, title, lines):
    return {"标题": title, "文件": name, "物理页": page_no, "正文": "\n".join(lines)}


def cases(folder):
    corning = "CORNING_2022_10K.pdf"
    lines = page(folder, corning, 75)
    stock = section(lines, "Inventories consisted of the following", "6. Leases")
    lease_start = lines.index("6. Leases")
    sources = {
        "A": source(corning, 75, "附注：存货及相邻的租赁项目", stock + lines[lease_start:lease_start+12]),
        "B": source(corning, 75, "资产负债项目摘录", stock[:5])}
    yield {"问题": "康宁在二〇二二财年末的存货合计是多少？请按财报列明构成与金额，使用百万美元。", "材料": sources}
    sources = {}
    for key, year, number in [("A", 2022, 39), ("B", 2021, 42)]:
        name = f"LOCKHEEDMARTIN_{year}_10K.pdf"
        rows = section(page(folder, name, number), "Summary operating results for each", "Unallocated items")
        sources[key] = source(name, number, f"{year} 年年报：分部经营结果", rows)
    question = "按洛克希德·马丁二〇二一年当年年报，哪个业务分部的经营利润最高？"
    yield {"问题": question, "材料": sources}
    yield {"问题": question + "请同时给出当期经营利润金额，使用百万美元。", "材料": sources}
    for company, name, clipped in [("AMD", "AMD_2022_10K.pdf", False),
                                   ("3M", "3M_2022_10K.pdf", False),
                                   ("3M", "3M_2022_10K.pdf", True)]:
        cover = page(folder, name, 1)
        rows = section(cover, "12(b) of the Act:", "12(g) of the Act:")
        # 表尾以真实下一节标题为界。删除下一节的值，避免将另一条款的 None 错认成本表的值。
        end = next(line for line in cover if "12(g) of the Act" in line).partition(":")[0] + ":"
        top = rows[:3]
        available = top if clipped else rows + [end]
        sources = {"A": source(name, 1, "封面证券摘录", top),
                   "B": source(name, 1, "封面证券登记清单", available)}
        yield {"问题": f"{company} 的二〇二二年年报封面登记清单中有在交易所挂牌的债券吗？如有，请列出所有交易代码。", "材料": sources}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = list(cases(args.pdfs))
    with args.output.open("x", encoding="utf8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
