"""Generate the 19 user-flow diagrams for the course report.

Run from the repository root:
    python docs/报告流程图/make_flowcharts.py

The script only writes PNG and SVG files beside itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Polygon


OUT = Path(__file__).resolve().parent
GAP = 1.72

plt.rcParams.update(
    {
        "font.family": "Microsoft YaHei",
        "axes.unicode_minus": False,
        # Embed glyph outlines so Chinese remains readable in Word's SVG import.
        "svg.fonttype": "path",
        "savefig.facecolor": "white",
    }
)

INK = "#1E344B"
LINE = "#52718E"
ACCENT = "#315FA3"
PROCESS_FILL = "#FFFFFF"
START_FILL = "#EAF3FF"
DECISION_FILL = "#FFF3E7"
DECISION_LINE = "#BF7A35"
SIDE_FILL = "#F5F8FC"
SIDE_WARN_FILL = "#FFF2EF"
SIDE_WARN_LINE = "#C76B59"


@dataclass(frozen=True)
class Node:
    text: str
    kind: str = "step"  # start, step, decision, end


@dataclass(frozen=True)
class Branch:
    at: int
    text: str
    end_text: str
    main_label: str = "是"
    side_label: str = "否"
    warn: bool = False


@dataclass(frozen=True)
class Chart:
    number: int
    slug: str
    title: str
    nodes: tuple[Node, ...]
    branches: tuple[Branch, ...] = ()


CHARTS = (
    Chart(
        1, "login_workspace", "登录与角色工作台",
        (
            Node("开始", "start"),
            Node("打开登录页"),
            Node("输入账号与口令\n或点击演示账号填入"),
            Node("账号、口令正确？", "decision"),
            Node("建立登录会话"),
            Node("按角色进入对应工作台\n医院／药企／研究员／管理员"),
            Node("结束", "end"),
        ),
        (Branch(3, "提示账号或口令错误", "重新输入", warn=True),),
    ),
    Chart(
        2, "selected_search", "中选记录查询与详情",
        (
            Node("开始", "start"),
            Node("打开中选／备供记录页"),
            Node("填写药品、企业、备注、省份\n及价格区间等条件"),
            Node("价格条件合法？", "decision"),
            Node("组合检索并分页展示"),
            Node("有匹配记录？", "decision"),
            Node("打开一条中选记录详情"),
            Node("查看来源、供应省份、\n同品规价格及医保匹配"),
            Node("结束", "end"),
        ),
        (
            Branch(3, "提示价格输入错误", "修改条件后重查", warn=True),
            Branch(5, "显示无匹配记录", "放宽条件后重查"),
        ),
    ),
    Chart(
        3, "catalog_search", "医保目录查询",
        (
            Node("开始", "start"),
            Node("打开医保目录页"),
            Node("输入通用名\n或选择甲／乙类"),
            Node("系统筛选目录条目"),
            Node("有匹配条目？", "decision"),
            Node("查看目录编号、剂型、\n医保类别及支付备注"),
            Node("结束", "end"),
        ),
        (Branch(4, "显示空结果", "调整条件后重查"),),
    ),
    Chart(
        4, "manufacturer_search", "生产企业查询",
        (
            Node("开始", "start"),
            Node("打开企业页"),
            Node("输入企业名称并选择范围\n有中选记录／全部企业"),
            Node("系统检索并分页展示"),
            Node("有匹配企业？", "decision"),
            Node("打开企业详情"),
            Node("查看中选记录、平均价\n及违规信息"),
            Node("可进入相关中选记录详情"),
            Node("结束", "end"),
        ),
        (Branch(4, "显示无匹配企业", "调整条件后重查"),),
    ),
    Chart(
        5, "violations", "违规名单查看",
        (
            Node("开始", "start"),
            Node("打开违规名单页"),
            Node("查看企业、药品、违规类型、\n处理日期及措施"),
            Node("需要查看公告原文？", "decision"),
            Node("点击来源公告链接\n在新页面打开原文"),
            Node("结束", "end"),
        ),
        (Branch(3, "继续浏览名单", "结束"),),
    ),
    Chart(
        6, "announcements", "公告来源追溯",
        (
            Node("开始", "start"),
            Node("打开公告页"),
            Node("查看标题、发布机构、日期\n及关联记录数量"),
            Node("需要查看公告原文？", "decision"),
            Node("点击原文链接\n在新页面打开公告"),
            Node("结束", "end"),
        ),
        (Branch(3, "继续浏览公告列表", "结束"),),
    ),
    Chart(
        7, "verify_violation", "核验一：违规与中选冲突",
        (
            Node("已登录用户", "start"),
            Node("打开核验中心\n四类结果同时计算"),
            Node("系统关联违规公告\n与仍有效的中选记录"),
            Node("存在冲突？", "decision"),
            Node("查看企业、药品、违规类型\n及中选记录状态"),
            Node("打开相关中选记录详情"),
            Node("结束", "end"),
        ),
        (Branch(3, "显示无矛盾", "结束"),),
    ),
    Chart(
        8, "verify_approval", "核验二：目录与历史批文证据",
        (
            Node("已登录用户", "start"),
            Node("打开核验中心\n四类结果同时计算"),
            Node("系统比对目录条目\n与历史真实批文证据"),
            Node("存在未匹配条目？", "decision"),
            Node("查看未匹配目录条目的\n编号、通用名及医保类别"),
            Node("结束", "end"),
        ),
        (Branch(3, "显示全部匹配", "结束"),),
    ),
    Chart(
        9, "verify_catalog", "核验三：集采与医保目录",
        (
            Node("已登录用户", "start"),
            Node("打开核验中心\n四类结果同时计算"),
            Node("按核心名比对中选品种\n与本库医保目录样本"),
            Node("存在未匹配品种？", "decision"),
            Node("查看未匹配通用名与核心名\n定位待复核品种"),
            Node("结束", "end"),
        ),
        (Branch(3, "显示全部匹配", "结束"),),
    ),
    Chart(
        10, "verify_price_gap", "核验四：同品规中选价差",
        (
            Node("已登录用户", "start"),
            Node("打开核验中心\n四类结果同时计算"),
            Node("筛选同批次、同药名、\n同剂型规格包装的真实记录"),
            Node("跨企业计算最高价、最低价\n保留价差大于 1 元的品规"),
            Node("有价差结果？", "decision"),
            Node("查看药品、企业数、\n最高价、最低价及价差"),
            Node("结束", "end"),
        ),
        (Branch(4, "显示暂无价差记录", "结束"),),
    ),
    Chart(
        11, "statistics", "统计分析",
        (
            Node("开始", "start"),
            Node("进入统计分析页"),
            Node("已登录？", "decision"),
            Node("系统运行五组 SQL 聚合"),
            Node("查看中选类型、企业价格、\n医保类别、省份供应和价格前十"),
            Node("结束", "end"),
        ),
        (Branch(2, "跳转登录页", "登录后返回统计页"),),
    ),
    Chart(
        12, "natural_language_query", "自然语言智能查询",
        (
            Node("开始", "start"),
            Node("打开智能查询页\n输入自然语言问题"),
            Node("已配置 API key？", "decision"),
            Node("模型生成 SQL"),
            Node("系统自动执行只读查询\n语法错误时尝试修正一次"),
            Node("查询成功？", "decision"),
            Node("展示结果与 SQL\n可编辑并重新执行"),
            Node("结束", "end"),
        ),
        (
            Branch(2, "进入 API 设置页", "配置后重新提问"),
            Branch(5, "显示错误信息", "修改问题后重试", warn=True),
        ),
    ),
    Chart(
        13, "manual_sql", "手动 SQL 查询",
        (
            Node("开始", "start"),
            Node("打开智能查询页\n展开手动输入 SQL"),
            Node("输入 SQL 并点击执行"),
            Node("系统校验只读与访问权限\n然后执行查询"),
            Node("执行成功？", "decision"),
            Node("展示结果表\n无匹配时显示空结果提示"),
            Node("结束", "end"),
        ),
        (Branch(4, "显示权限或 SQL 错误", "修改 SQL 后重试", warn=True),),
    ),
    Chart(
        14, "api_settings", "大模型 API 设置",
        (
            Node("开始", "start"),
            Node("打开 API 设置页"),
            Node("填写接口地址、模型\n及 API key 或清除选项"),
            Node("点击保存"),
            Node("清除当前 key？", "decision"),
            Node("保存新 key 或保留原 key\n同时保存地址与模型"),
            Node("跳转智能查询页", "end"),
        ),
        (Branch(4, "清除当前会话 key\n并保存地址与模型", "跳转智能查询页", main_label="否", side_label="是"),),
    ),
    Chart(
        15, "admin_add", "管理员新增模拟中选记录",
        (
            Node("管理员已登录", "start"),
            Node("进入管理工作台\n点击新增中选记录"),
            Node("填写序号、药品、价格、企业\n并选择模拟供应省份"),
            Node("提交表单\n系统写入模拟记录"),
            Node("保存成功？", "decision"),
            Node("跳转新增记录详情"),
            Node("结束", "end"),
        ),
        (Branch(4, "提示失败，重新填写", "修改后重新提交", warn=True),),
    ),
    Chart(
        16, "admin_edit", "管理员编辑模拟中选记录",
        (
            Node("管理员已登录", "start"),
            Node("打开模拟中选记录详情\n点击编辑"),
            Node("修改药品、剂型、规格、价格\n企业、状态及模拟供应省份"),
            Node("提交保存\n系统更新模拟记录"),
            Node("保存成功？", "decision"),
            Node("跳转更新后的记录详情"),
            Node("结束", "end"),
        ),
        (Branch(4, "提示失败，重新修改", "修改后重新提交", warn=True),),
    ),
    Chart(
        17, "admin_delete", "管理员删除模拟中选记录",
        (
            Node("管理员已登录", "start"),
            Node("打开模拟中选记录详情\n点击删除"),
            Node("确认删除？", "decision"),
            Node("删除模拟供应省份\n及该条中选记录"),
            Node("返回中选记录列表"),
            Node("结束", "end"),
        ),
        (Branch(2, "取消删除\n保留原记录", "结束"),),
    ),
    Chart(
        18, "admin_invalidate", "管理员标记中选记录失效",
        (
            Node("管理员已登录", "start"),
            Node("在工作台或详情页找到\n有效记录，点击标记失效"),
            Node("确认操作？", "decision"),
            Node("将记录状态更新为失效"),
            Node("返回核验中心\n刷新违规冲突结果"),
            Node("结束", "end"),
        ),
        (Branch(2, "取消操作\n记录保持有效", "结束"),),
    ),
    Chart(
        19, "audit_history", "管理员查看操作审计",
        (
            Node("管理员已登录", "start"),
            Node("进入管理工作台"),
            Node("系统按时间显示\n最近 20 条操作"),
            Node("需要追查某条记录？", "decision"),
            Node("从中选记录列表\n打开目标记录详情"),
            Node("查看变更历史\n展开操作前后数据"),
            Node("结束", "end"),
        ),
        (Branch(3, "继续查看最近操作", "结束"),),
    ),
)


def node_size(kind: str, side: bool = False) -> tuple[float, float]:
    if kind in ("start", "end"):
        return (2.35 if not side else 2.55, 0.74)
    if kind == "decision":
        return 3.75, 1.12
    return (3.95 if not side else 3.35, 1.02 if not side else 0.88)


def draw_node(ax, x: float, y: float, node: Node, *, side: bool = False, warn: bool = False):
    w, h = node_size(node.kind, side)
    if node.kind in ("start", "end"):
        patch = Ellipse((x, y), w, h, facecolor=START_FILL, edgecolor=ACCENT, linewidth=1.55)
    elif node.kind == "decision":
        patch = Polygon(
            ((x, y + h / 2), (x + w / 2, y), (x, y - h / 2), (x - w / 2, y)),
            closed=True, facecolor=DECISION_FILL, edgecolor=DECISION_LINE, linewidth=1.55,
        )
    else:
        patch = FancyBboxPatch(
            (x - w / 2, y - h / 2), w, h,
            boxstyle="round,pad=0.03,rounding_size=0.10",
            facecolor=SIDE_WARN_FILL if warn else (SIDE_FILL if side else PROCESS_FILL),
            edgecolor=SIDE_WARN_LINE if warn else LINE,
            linewidth=1.4,
        )
    ax.add_patch(patch)
    ax.text(
        x, y, node.text,
        ha="center", va="center", fontsize=10.7 if side else 11.2,
        color=INK, linespacing=1.38,
        fontweight="bold" if node.kind in ("start", "end") else "normal",
        zorder=5,
    )


def arrow(ax, x1: float, y1: float, x2: float, y2: float):
    ax.add_patch(
        FancyArrowPatch(
            (x1, y1), (x2, y2),
            arrowstyle="-|>", mutation_scale=12.5,
            linewidth=1.45, color=LINE,
            shrinkA=0, shrinkB=0,
            zorder=2,
        )
    )


def draw_chart(chart: Chart):
    has_side = bool(chart.branches)
    mx = -1.66 if has_side else 0.0
    sx = 3.23
    last_y = -(len(chart.nodes) - 1) * GAP
    fig_width = 8.35 if has_side else 7.05
    fig_height = max(5.45, (len(chart.nodes) - 1) * 0.88 + 2.2)
    fig, ax = plt.subplots(figsize=(fig_width, fig_height), dpi=220)
    fig.patch.set_facecolor("white")
    ax.set_xlim((-4.65, 5.55) if has_side else (-4.55, 4.55))
    ax.set_ylim(last_y - 1.17, 1.72)
    ax.axis("off")

    ax.text(
        -4.37 if has_side else -4.27, 1.22,
        f"图 3-{chart.number}  {chart.title}",
        ha="left", va="center", fontsize=15.3, fontweight="bold", color=INK,
    )
    ax.plot(
        [-4.39 if has_side else -4.29, 5.30 if has_side else 4.29],
        [0.79, 0.79], color="#DCE5EF", linewidth=1.25,
    )

    branches = {b.at: b for b in chart.branches}
    for i in range(len(chart.nodes) - 1):
        n1, n2 = chart.nodes[i], chart.nodes[i + 1]
        y1, y2 = -i * GAP, -(i + 1) * GAP
        _, h1 = node_size(n1.kind)
        _, h2 = node_size(n2.kind)
        arrow(ax, mx, y1 - h1 / 2 - 0.04, mx, y2 + h2 / 2 + 0.06)
        if i in branches:
            ax.text(
                mx + 0.23, (y1 - h1 / 2 + y2 + h2 / 2) / 2,
                branches[i].main_label, ha="left", va="center",
                fontsize=10.1, color=ACCENT, fontweight="bold",
            )

    for b in chart.branches:
        y = -b.at * GAP
        main_w, _ = node_size(chart.nodes[b.at].kind)
        side_w, side_h = node_size("step", True)
        end_w, end_h = node_size("end", True)
        arrow(ax, mx + main_w / 2 + 0.07, y, sx - side_w / 2 - 0.08, y)
        ax.text(
            (mx + main_w / 2 + sx - side_w / 2) / 2,
            y + 0.23, b.side_label, ha="center", va="bottom",
            fontsize=10.1, color=ACCENT, fontweight="bold",
        )
        end_y = y - 1.12
        arrow(ax, sx, y - side_h / 2 - 0.05, sx, end_y + end_h / 2 + 0.05)

    for i, node in enumerate(chart.nodes):
        draw_node(ax, mx, -i * GAP, node)
    for b in chart.branches:
        y = -b.at * GAP
        draw_node(ax, sx, y, Node(b.text), side=True, warn=b.warn)
        draw_node(ax, sx, y - 1.12, Node(b.end_text, "end"), side=True)

    stem = f"{chart.number:02d}_{chart.slug}"
    fig.savefig(OUT / f"{stem}.png", dpi=220, bbox_inches="tight", pad_inches=0.12)
    svg_path = OUT / f"{stem}.svg"
    fig.savefig(svg_path, bbox_inches="tight", pad_inches=0.12)
    svg_text = svg_path.read_text(encoding="utf-8")
    svg_path.write_text("\n".join(line.rstrip() for line in svg_text.splitlines()) + "\n",
                        encoding="utf-8")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for chart in CHARTS:
        draw_chart(chart)
        print(f"{chart.number:02d} {chart.title}")


if __name__ == "__main__":
    main()
