"""Generate realistic (but synthetic) WeChat / Alipay bill files for QA.

All personal identifiers are fake. Dates are 2026-12 (current QA month).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

OUT = Path(__file__).resolve().parent / "fixtures"
OUT.mkdir(parents=True, exist_ok=True)

WECHAT_XLSX_ROWS = [
    # tx_no, time, direction, amount, status, merchant, pay_method, kind, merchant_order_no, item_desc, note
    ("WX20261202001", datetime(2026, 12, 2, 12, 31, 20), "支出", "¥68.50", "支付成功", "美团外卖", "微信零钱", "商户消费", "M20261202001", "美团外卖订单", "/"),
    ("WX20261203002", datetime(2026, 12, 3, 8, 15, 0), "支出", "¥35.00", "支付成功", "星巴克", "招商银行储蓄卡(1234)", "商户消费", "M20261203002", "拿铁大杯", "/"),
    ("WX20261204003", datetime(2026, 12, 4, 19, 5, 0), "支出", "¥42.30", "支付成功", "滴滴出行", "微信零钱", "商户消费", "M20261204003", "快车行程", "/"),
    ("WX20261205004", datetime(2026, 12, 5, 10, 0, 0), "/", "¥500.00", "提现成功", "招商银行储蓄卡(1234)", "微信零钱", "零钱提现", "", "/", "/"),
    ("WX20261206005", datetime(2026, 12, 6, 14, 0, 0), "支出", "¥88.80", "支付成功", "美团外卖", "微信零钱", "商户消费", "M20261206005", "周末午餐", "/"),
    ("WX20261206005", datetime(2026, 12, 6, 15, 30, 0), "收入", "¥88.80", "已全额退款", "美团外卖", "微信零钱", "商户消费退款", "M20261206005R", "退款-周末午餐", "/"),
    ("WX20261207007", datetime(2026, 12, 7, 9, 20, 0), "支出", "¥15.00", "支付成功", "个人收款码", "微信零钱", "商户消费", "", "", "/"),
    ("WX20261208008", datetime(2026, 12, 8, 11, 0, 0), "支出", "¥20.00", "交易关闭", "测试商户", "微信零钱", "商户消费", "M20261208008", "商品", "/"),
    ("WX20261208009", datetime(2026, 12, 8, 12, 0, 0), "支出", "¥1,299.00", "支付成功", "京东商城", "招商银行储蓄卡(1234)", "商户消费", "M20261208009", "京东购物", "/"),
    ("WX20261209010", datetime(2026, 12, 9, 9, 0, 0), "支出", "¥200.00", "支付成功", "张三", "微信零钱", "转账", "", "/", "朋友聚餐AA"),
    ("WX20261209011", datetime(2026, 12, 9, 9, 30, 0), "支出", "¥28.00", "支付成功", "美团外卖", "微信零钱", "商户消费", "M20261209011", "早餐", "/"),
]

WECHAT_HEADER = ["交易单号", "交易时间", "收/支", "金额(元)", "当前状态", "交易对方", "支付方式", "交易类型", "商户单号", "商品说明", "备注"]


def write_wechat_xlsx(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "微信支付账单"
    ws.append(["微信支付账单明细"])
    ws.append(["导出时间：2026-12-09 13:30:00"])
    ws.append(["账号：wxid_qa_demo_001"])
    ws.append([])
    ws.append(WECHAT_HEADER)
    for row in WECHAT_XLSX_ROWS:
        ws.append(list(row))
    wb.save(path)


def write_wechat_csv_reordered(path: Path) -> None:
    """Old-style WeChat CSV: same event IDs, shuffled order, plus two brand-new rows."""
    rows = [
        WECHAT_XLSX_ROWS[5],  # refund of 88.80
        WECHAT_XLSX_ROWS[0],  # 美团 68.50
        ("WX20261210012", datetime(2026, 12, 9, 10, 0, 0), "支出", "¥58.00", "支付成功", "瑞幸咖啡", "微信零钱", "商户消费", "M20261210012", "生椰拿铁", "/"),
        WECHAT_XLSX_ROWS[3],  # transfer 500
        WECHAT_XLSX_ROWS[1],  # 星巴克 35.00
        ("WX20261210013", datetime(2026, 12, 9, 10, 10, 0), "支出", "¥22.00", "支付成功", "全家便利店", "微信零钱", "商户消费", "M20261210013", "早餐", "/"),
    ]
    buffer = io.StringIO()
    buffer.write("微信支付账单明细\n")
    buffer.write("导出时间：2026-12-09 13:30:00\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(WECHAT_HEADER)
    for row in rows:
        formatted = list(row)
        formatted[1] = row[1].strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow(formatted)
    path.write_text(buffer.getvalue(), encoding="utf-8")


ALIPAY_HEADER = ["交易时间", "交易分类", "交易对方", "商品说明", "收/支", "金额", "收/付款方式", "交易状态", "交易订单号", "商家订单号", "备注"]
ALIPAY_ROWS = [
    ("2026-12-02 18:00:00", "餐饮美食", "肯德基", "全家桶", "支出", "¥128.00", "余额宝", "交易成功", "ALI20261202001\t", "M-ALI-001\t", "/"),
    ("2026-12-03 09:10:00", "交通出行", "高德打车", "打车费", "支出", "56.70", "花呗", "交易成功", "ALI20261203002", "M-ALI-002", "/"),
    ("2026-12-04 12:00:00", "转账红包", "李四", "转账", "收入", "500.00", "余额", "交易成功", "ALI20261204003", "", "/"),
    ("2026-12-05 10:00:00", "转账", "余额宝", "余额宝转出", "不计收支", "1,000.00", "余额", "交易成功", "ALI20261205004", "", "/"),
    ("2026-12-06 20:00:00", "一般消费", "天猫超市", "退款-日用品", "不计收支", "66.60", "余额宝", "退款成功", "ALI20261206005", "", "/"),
    ("2026-12-07 11:00:00", "一般消费", "测试商家", "商品", "支出", "30.00", "余额", "交易关闭", "ALI20261207006", "", "/"),
    ("2026-12-08 08:00:00", "餐饮美食", "瑞幸咖啡", "生椰拿铁", "支出", "19.90", "余额宝", "交易成功", "ALI20261208007", "", "/"),
    ("2026-12-09 07:00:00", "生活缴费", "国家电网", "电费", "支出", "100.00", "余额", "交易成功", "ALI20261209008", "", "/"),
]


def render_alipay() -> str:
    buffer = io.StringIO()
    buffer.write("支付宝交易记录明细查询\n")
    buffer.write("账号：qa_demo@example.com\n")
    buffer.write("起始日期：2026-12-01 00:00:00  终止日期：2026-12-09 23:59:59\n")
    buffer.write("---------------------------------交易记录明细列表------------------------------------\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(ALIPAY_HEADER)
    for row in ALIPAY_ROWS:
        writer.writerow(list(row))
    buffer.write("--- 以下为账单尾部说明，不应被解析 ---\n")
    buffer.write("导出时间：2026-12-09 13:40:00\n")
    buffer.write("温馨提示：本账单仅供个人对账使用\n")
    return buffer.getvalue()


def write_alipay(path: Path, encoding: str) -> None:
    path.write_bytes(render_alipay().encode(encoding))


def write_upload_limits(path_rows: Path, path_cells: Path, path_missing: Path, path_precision: Path, path_small: Path) -> None:
    header = "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n"
    row = "2026-12-09 12:00:00,支出,1.00,支付成功,{},测试商户,微信零钱,商户消费,商品\n"
    path_rows.write_text(header + "".join(row.format(f"LIMIT{i}") for i in range(10_001)), encoding="utf-8")
    wide_row = "2026-12-09 12:00:00," + ",".join(["x"] * 31) + "\n"
    path_cells.write_text(header.rstrip("\n") + "," + ",".join(["c"] * 23) + "\n" + wide_row * 9_600, encoding="utf-8")
    path_missing.write_text("交易时间,收/支,金额(元),当前状态,交易单号,支付方式,交易类型\n2026-12-09 12:00:00,支出,1.00,支付成功,missing,零钱,商户消费\n", encoding="utf-8")
    path_precision.write_text(header + "2026-12-09 12:00:00,支出,19.999,支付成功,PREC1,测试商户,微信零钱,商户消费,商品\n", encoding="utf-8")
    path_small.write_text(
        header
        + "2026-12-09 11:00:00,支出,66.00,支付成功,SMALL001,老王家饺子馆,微信零钱,商户消费,午餐\n"
        + "2026-12-09 11:30:00,支出,18.00,支付成功,SMALL002,老王家饺子馆,微信零钱,商户消费,晚餐\n",
        encoding="utf-8",
    )


def write_mutation_bill(path: Path, prefix: str) -> None:
    content = (
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n"
        f"2026-06-15 12:00:00,支出,12.00,支付成功,{prefix}001,六月测试商户,微信零钱,商户消费,午餐\n"
        f"2026-06-15 18:00:00,支出,8.00,支付成功,{prefix}002,六月测试商户,微信零钱,商户消费,晚餐\n"
    )
    path.write_text(content, encoding="utf-8")


def write_final_wechat_bill(path: Path) -> None:
    content = (
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n"
        "2026-12-09 12:10:00,支出,45.00,支付成功,FINAL001,老乡鸡,微信零钱,商户消费,午餐\n"
        "2026-12-09 12:20:00,支出,9.90,支付成功,FINAL002,便利蜂,微信零钱,商户消费,饮料\n"
    )
    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    write_wechat_xlsx(OUT / "wechat_2026_12.xlsx")
    write_wechat_csv_reordered(OUT / "wechat_2026_12_reordered.csv")
    write_alipay(OUT / "alipay_2026_12_gb18030.csv", "gb18030")
    write_alipay(OUT / "alipay_2026_12_utf8sig.csv", "utf-8-sig")
    write_upload_limits(
        OUT / "too_many_rows.csv",
        OUT / "too_many_cells.csv",
        OUT / "missing_columns.csv",
        OUT / "invalid_precision.csv",
        OUT / "small_commit.csv",
    )
    write_mutation_bill(OUT / "mutation_rollback.csv", "MUT")
    write_mutation_bill(OUT / "mutation_delete.csv", "DEL")
    write_final_wechat_bill(OUT / "final_wechat.csv")
    for path in sorted(OUT.iterdir()):
        print(path.name, path.stat().st_size)
