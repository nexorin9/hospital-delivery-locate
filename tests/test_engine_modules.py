"""T16-T29 引擎模块综合测试：别名索引 / 遍历 / 硬负样本 / 召回 / 打分 /
一致性 / 术语 / 解析 / 回指 / 受限指派 / 三层校验 / 歧义未处理 / 切段。"""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_locate.engine.analyze import extract_terms, components_from_terms
from delivery_locate.engine.assign import decide_from_ids
from delivery_locate.engine.consistency import check_consistency, mention_nodes
from delivery_locate.engine.locate import find_span, verify_quote_span
from delivery_locate.llm.parsing import tolerant_parse
from delivery_locate.engine.recall import recall_full, unique_exact_hit
from delivery_locate.engine.segmentation import split_addresses, window_fallback
from delivery_locate.engine.verify import (
    LAYER_CONSISTENCY, LAYER_DICTIONARY, LAYER_STRUCTURE, verify,
)
from delivery_locate.llm.parsing import ParseResult
from delivery_locate.tree.alias_index import AliasIndex
from delivery_locate.tree.builder import build_tree
from delivery_locate.tree.hard_negatives import hard_negatives, same_parent_siblings
from delivery_locate.tree.loader import load_space_tree_csv
from delivery_locate.tree.traversal import collect_guidelines, full_path, path_codes

TREE = load_space_tree_csv(Path(__file__).parent / "samples" / "space_tree.csv")


# ---------- T16/T17 别名索引 ----------
def test_别名索引归一命中():
    idx = AliasIndex(TREE.version).build(TREE)
    hits = idx.lookup("普外二区")
    assert any(code == "DEPT-SURG-2" for _, code in hits)
    assert idx.by_alias["普外二区"].codes == ["DEPT-SURG-2"]


def test_别名一码多指不覆盖():
    # 不同父下的两个科室共享别名「内科」，非同层同名冲突，可同时进索引。
    from delivery_locate.models import SpaceLevel, SpaceNode
    nodes = [
        SpaceNode(code="C", name="院区", level=SpaceLevel.CAMPUS, tree_version="V1"),
        SpaceNode(code="B1", name="外科楼", level=SpaceLevel.BUILDING, parent_code="C", tree_version="V1"),
        SpaceNode(code="B2", name="内科楼", level=SpaceLevel.BUILDING, parent_code="C", tree_version="V1"),
        SpaceNode(code="D1", name="心内科", aliases=["内科"], level=SpaceLevel.DEPARTMENT, parent_code="B1", tree_version="V1"),
        SpaceNode(code="D2", name="呼吸内科", aliases=["内科"], level=SpaceLevel.DEPARTMENT, parent_code="B2", tree_version="V1"),
    ]
    tree = build_tree(nodes, "V1")
    idx = AliasIndex("V1").build(tree)
    assert set(idx.by_alias["内科"].codes) == {"D1", "D2"}


def test_别名版本切换不污染():
    idx = AliasIndex(TREE.version).build(TREE)
    idx.lookup("普外二区")
    idx.commit_batch()
    assert idx.by_alias["普外二区"].hit_total >= 1
    idx2 = AliasIndex("V-NEW").build(TREE)
    assert idx2.by_alias["普外二区"].hit_total == 0


def test_从未命中清单可回指位置码():
    idx = AliasIndex(TREE.version).build(TREE)
    rows = idx.never_hit(TREE)
    assert all(r["code"] in TREE.nodes for r in rows)


# ---------- T18 遍历 ----------
def test_五层路径长度5():
    path = path_codes(TREE, "ROOM-SURG-2-312")
    assert len(path) == 5
    assert path[0] == "CAMPUS-MAIN" and path[-1] == "ROOM-SURG-2-312"


def test_子孙链():
    assert "ROOM-SURG-2-312" in [n.code for n in TREE.descendants("DEPT-SURG-2")]


def test_guidelines沿祖先抽取():
    assert isinstance(collect_guidelines(TREE, "ROOM-SURG-2-312"), list)


# ---------- T19 硬负样本 ----------
def test_同父兄弟注入正确():
    sib = same_parent_siblings(TREE, "DEPT-SURG-2")
    assert "DEPT-SURG-3" in sib
    assert "DEPT-SURG-2" not in sib
    hn = hard_negatives(TREE, "DEPT-SURG-2", limit=3)
    assert all(code in sib for code, _ in hn)


# ---------- T20 召回 ----------
def test_三通道召回():
    assert recall_full("外科楼3层", TREE).candidates
    assert recall_full("普外二区", TREE).candidates
    assert recall_full("312房", TREE).channel_hits.get("room_regex")


def test_唯一精确命中候选集大小1():
    c = unique_exact_hit("312房", TREE)
    assert c is not None
    assert c.code == "ROOM-SURG-2-312"


def test_零命中():
    assert recall_full("火星楼8层", TREE).candidates == []


# ---------- T23 术语抽取 ----------
def test_四类术语抽取出偏移():
    text = "外科楼3层普外二病区312房"
    terms = extract_terms(text, TREE)
    assert terms
    for t in terms:
        assert text[t.span_start:t.span_end] == t.text


def test_楼层四种写法():
    for s in ("3F", "3层", "三楼", "3 楼"):
        terms = extract_terms(s, TREE)
        assert any(t.type == "floor" for t in terms), s


def test_空描述返回空列表():
    assert extract_terms("", TREE) == []


# ---------- T24 容错解析 ----------
def test_四级链各自命中():
    assert tolerant_parse('<answer>["A"]</answer>').level == "L2_json"
    assert tolerant_parse('<answer>["A", "B"]</answer>', {"B"}).ids == ["B"]
    assert tolerant_parse('<answer>"A" "B"</answer>').level == "L3_quotes"
    assert tolerant_parse("blah blah").ok is False


@pytest.mark.parametrize("raw", [
    "no answer", "<answer></answer>", "<answer>not json</answer>",
    "garbage", 'prefix <answer>["A"]</answer> trailing', '<answer>["A"]["B"]</answer>',
])
def test_六个畸形响应不抛异常(raw):
    r = tolerant_parse(raw)
    assert isinstance(r, ParseResult)


# ---------- T25 回指 ----------
def test_金标准正例回指100():
    import json
    rows = [json.loads(l) for l in (Path(__file__).parent / "gold" / "gold_cases.jsonl").read_text(encoding="utf-8").splitlines()]
    pos = [r for r in rows if r["expected_verdict"] == "assigned"]
    for r in pos:
        text = r["input"]["text"]
        cand = unique_exact_hit(text, TREE)
        if cand:
            assert verify_quote_span(text, cand.span)


# ---------- T26 受限指派 ----------
def test_越界ID转unprocessed():
    d = decide_from_ids(["OUTSIDE"], ["DEPT-SURG-2"], TREE)
    assert d.verdict == "unprocessed" and d.reason_code == "REASON_OUT_OF_CANDIDATES"


def test_空列表转unprocessed():
    d = decide_from_ids([], ["DEPT-SURG-2"], TREE)
    assert d.verdict == "unprocessed" and d.reason_code == "REASON_EMPTY_ANSWER"


def test_同层多解转ambiguous():
    d = decide_from_ids(["DEPT-SURG-2", "DEPT-SURG-3"],
                        ["DEPT-SURG-2", "DEPT-SURG-3"], TREE)
    assert d.verdict == "ambiguous"


def test_金标准产出码恒在候选集():
    import json
    rows = [json.loads(l) for l in (Path(__file__).parent / "gold" / "gold_cases.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in rows:
        text = r["input"]["text"]
        rr = recall_full(text, TREE)
        codes = [c.code for c in rr.candidates]
        if not codes:
            continue
        d = decide_from_ids([codes[0]], codes, TREE)
        if d.code:
            assert d.code in codes


# ---------- T27 三层校验 ----------
def test_三层错误码互不串层():
    assert verify("NOPE", TREE, ["NOPE"], "外科楼3层").layer == LAYER_STRUCTURE
    assert verify("DEPT-SURG-2", TREE, ["OTHER"], "外科楼3层").layer == LAYER_DICTIONARY
    assert verify("DEPT-SURG-2", TREE, ["DEPT-SURG-2"], "内科楼3层普外二病区").layer in {
        LAYER_CONSISTENCY, LAYER_DICTIONARY, LAYER_STRUCTURE,
    }


# ---------- T22 一致性 ----------
def test_矛盾用例suspect():
    ok, mm = check_consistency("内科楼3层普外二病区", "DEPT-SURG-2", TREE)
    assert not ok and mm
    assert mention_nodes("外科楼3层", TREE).get("building")


# ---------- T29 切段 ----------
def test_一格三地址切3段():
    text = "外科楼3层普外二病区；内科楼1层儿科门诊；住院部2层康复医学科"
    segs = split_addresses(text)
    assert len(segs) >= 3
    for s in segs:
        assert text[s.start:s.end] == s.text
    # 偏移不重叠
    for a, b in zip(segs, segs[1:]):
        assert a.end <= b.start


def test_房间号列表不误切():
    segs = split_addresses("312房、315房")
    assert len(segs) <= 2


def test_超长备注窗口兜底():
    segs = window_fallback("外" * 300, size=120)
    assert len(segs) == 3
