#!/usr/bin/env python3
"""Build packs/public/cleveland from a fetched Cleveland Open Access subset.

Inputs (produced by spec/tools/fetch_cleveland.py or the S1 worker run):
  /tmp/cle1000.json     list of 1000 artwork records from
                        https://openaccess-api.clevelandart.org/api/artworks/?cc0=1&has_image=1
                        paginated 50 at a time (limit>=100 504s upstream)
  /tmp/cle_images/      the matching _web.jpg images (never _full.tif)

Output: packs/public/cleveland/ (manifest.json, media/, narrative/, licenses/).
Usage: python3 spec/tools/build_cleveland.py [--repo-root .]
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path

CONTENT_DATE = "2026-12-16"
ATTRIBUTION_SUFFIX = "Cleveland Museum of Art, Open Access (CC0)"

# 10 exhibits with hand-written zh/en docent texts, chosen across departments.
NARRATIVE = {
    "2020.108": {
        "zh": "这是法国纳比派代表莫里斯·德尼 1891 年的《佩罗斯-吉雷克的朝圣行列》。纳比派自称"
              "“先知”,他们拒绝自然主义与物质主义,主张回到画面本身:平涂的色块、装饰性的构图、"
              "主观化的色彩。画中布列塔尼的朝圣者与游行者挤满原野,红白黑三色化作节奏而非写实——"
              "请注意德尼如何把人群简化成近乎抽象的色点,却仍让你感到节日的喧闹。",
        "en": "Maurice Denis painted this procession at Perros-Guirec in Brittany in 1891. The Nabis — "
              "a group calling themselves ‘Prophets’ — rejected naturalism in favor of flat color fields and "
              "decorative composition. Pilgrims and sightseers crowd the field, but Denis reduces them to "
              "rhythms of red, white and black. Look closely: the figures become nearly abstract dabs of "
              "color, yet the festival noise still reaches you.",
    },
    "2015.161": {
        "zh": "马克斯·卡利什 1926 年的青铜雕塑《排队领面包的人》,讲的正是克利夫兰自己的故事。"
              "大萧条时期,底特律与克利夫兰的失业工人在面包救济站前排出长队。卡利什说,他的灵感"
              "来自乘公共汽车时看到的失业者——他们沉默、僵直、像被冻结在时间里。请把视线放低:每个人"
              "都微微前倾,帽子压得很低,青铜的冷硬把饥饿凝固成了姿态。",
        "en": "Max Kalish’s 1926 bronze tells a Cleveland story: the bread lines of the Great Depression, "
              "when out-of-work men queued for charitable meals. Kalish said his inspiration came from "
              "watching the unemployed from a city bus — men standing rigid, silent, frozen in time. Lower "
              "your gaze: each figure leans forward slightly, hats pulled down, hunger fixed in bronze.",
    },
    "1916.1043": {
        "zh": "德加画了一千多幅 ballet 题材作品,但他最偏爱的不是华丽的谢幕,而是后台的瞬间:"
              "擦汗的舞者、整理鞋带的女孩、打哈欠的群演。这件约 1896 年的粉彩素描《舞者》正是如此——"
              "没有观众,只有排练间隙的身体。德加喜欢用素描纸转印的技法,让线条带着排练室灯光下的"
              "模糊感。请留意她的重心:单腿支撑、肩膀垮下来,那是舞者才知道的疲惫。",
        "en": "Degas depicted the ballet in more than a thousand works, but he loved the private, offstage "
              "moments — a dancer wiping sweat, a girl adjusting her shoe. This pastel of c. 1896 shows "
              "exactly that: no audience, only a body between rehearsals. Degas transferred the drawing "
              "onto tracing paper so the line keeps a softness, like rehearsal-hall light. Notice her "
              "weight distribution — the slumped shoulder is fatigue only a dancer knows.",
    },
    "1916.1565": {
        "zh": "这顶米兰工匠 Antonio Missaglia 打造的“战争帽”约制于 1475–1500 年。这类开顶头盔从 "
              "13 世纪一直用到 14 世纪末,可以说是现代军盔的祖先。它由一名佛罗伦萨士兵的遗产赠入"
              "克利夫兰——头盔曾长年埋在地里,如今你能看到锻打钢板上时间留下的凹痕与锈色。请绕着"
              "看一圈:帽檐的弧度如何把刀锋引开,这就是十五世纪的材料学。",
        "en": "This ‘war hat’ — an open-field helmet — was made by the Milanese armorer Antonio Missaglia "
              "around 1475–1500. Helmets of this open type served from the 1200s into the 1400s and are "
              "the ancestor of today’s military helmet. Walk around it: study how the domed shape deflects "
              "a blade. That curvature is fifteenth-century material science.",
    },
    "1924.197": {
        "zh": "这是一件公元前 470–460 年的阿提卡红绘混酒器(column krater),画师名号已不可考,"
              "学界称其为“猪画师”(Pig Painter)。古希腊人喝酒要兑水,混酒器就是宴会(symposium)"
              "上的必备。器身一面画着宴饮作乐(komos)——醉汉被女仆搀扶回家;另一面是宴会前的准备。"
              "请对比两面的酒神符号:饮酒既是欢愉,也是危险的隐喻。",
        "en": "This Attic red-figure column krater dates to 470–460 BCE; its painter is known only by the "
              "scholarly name ‘Pig Painter’. Greeks mixed wine with water, so this vessel was essential at "
              "the symposium — the drinking party. One side shows a komos, a revel where a drunkard is "
              "helped home; the other shows preparations. Compare the Dionysian imagery on both sides: "
              "drinking as pleasure, and as peril.",
    },
    "1926.211": {
        "zh": "丢勒 1514 年的铜版画《忧郁 I》是版画史上最著名的谜。画面里,一位带翼的天使坐在"
              "工具箱旁沉思;身边散落着圆规、锯子、天平——几何与工艺的工具,却一件也用不起来。"
              "背景墙上刻着一个四阶幻方,对角线中间一行藏着 1514 这个年份。忧郁在这里不是情绪低落,"
              "而是文艺复兴对“创造者的孤独”的自画像。数一数幻方,再找找那只懒洋洋趴着的狗。",
        "en": "Dürer’s 1514 engraving Melencolia I is the most famous riddle in the history of printmaking. "
              "A winged genius sits brooding beside a toolbox; compass, saw and balance lie scattered — "
              "tools of geometry that seem unusable. A magic square on the wall hides the date 1514 in its "
              "middle row. Melancholy here is not sadness but the Renaissance self-portrait of creative "
              "solitude. Verify the square yourself, then find the dog slumped in the corner.",
    },
    "1933.220": {
        "zh": "南宋米友仁的《云山图》手卷。米友仁与其父米芾并称“大小米”,发展出一套用湿墨晕染"
              "表现烟雨山水的“米氏云山”。这幅画画的是新环境里的第一眼:江畔群峰隐现于云气,不勾"
              "轮廓、不皴山石,只靠墨色的层层湿润把雾气画得可以触摸。这是中国艺术史上最早把“天气”"
              "本身当主题画的尝试之一——请凑近看墨色如何在水汽里呼吸。",
        "en": "This handscroll by Mi Youren (Southern Song) captures a lush, misty riverscape — the view of "
              "a new landscape, painted in a moment of peace. With his father Mi Fu he is one of the ‘Two "
              "Mis’, founders of the ‘Mi-family clouds and mountains’ style: no outlines, no texture "
              "strokes, only layered wet ink that makes fog tangible. It is among the earliest attempts to "
              "make weather itself the subject. Move close: watch the ink breathe inside the mist.",
    },
    "1944.490": {
        "zh": "这是帖木儿王朝画师比赫扎德(Bihzad)约 1485 年为一个专辑(album)绘制的双页对开"
              "中的左页:右页是波斯诗句,左页是宫廷行营外的生活场景。左上角的乐师们为宴飨奏乐,"
              "厨师在烤肉,侍从往来穿行——15 世纪波斯的宫廷日常被压缩进这一方书页。金箔与不透明"
              "水彩在灯下会闪。请注意透视的“不合理”:所有人都在同一个平面上对你微笑,这是细密画"
              "的叙事语法,不是缺陷。",
        "en": "By the court painter Bihzad, c. 1485, this is the left half of a double-page album folio "
              "from Timurid Afghanistan or Iran; the facing page carries Persian verses. Musicians set the "
              "mood outside a royal encampment while a cook prepares meat — a compress of courtly daily "
              "life on one page. Gold and opaque watercolor still glitter under light. Note the ‘wrong’ "
              "perspective: every figure addresses you on one plane. That is the narrative grammar of the "
              "miniature, not a flaw.",
    },
    "1960.197": {
        "zh": "这尊阿弥陀佛立像出自 1269 年日本奈良的佛雕师宽春(Kōshun)之手,用的是漆树木——"
              "整尊像由两块模板木拼合,内部中空,这是日本佛雕的最高工艺。像内藏有经文档(case:"
              "内部装进了经文与造像记),所以这尊佛不只是一件雕塑,而是一台“接引机器”:阿弥陀佛"
              "伸手相迎,来接临终的念佛人往生极乐。请看他的手与脸——慈悲被刻成了具体的姿态。",
        "en": "This statue of Amida Nyorai was carved in 1269 by Kōshun, a master sculptor of Nara, Japan. "
              "It is hollow, built from two cypress blocks joined with hidden joinery — the pinnacle of "
              "Japanese sculptural craft. Documents were inserted inside the statue, so this Buddha is "
              "also a machine of welcome: Amida’s outstretched hand comes to receive the dying devotee "
              "into the Pure Land. Study the hand and face — compassion carved as a specific gesture.",
    },
    "2011.37": {
        "zh": "这是朝鲜王朝画家池泽均(Yi Taek-gyun)的十扇屏风《书案与文房具》(chaekgado,即"
              "“书架图”)。这类题材约 18 世纪后半出现,在 19 世纪的士大夫中极盛——屏风不画山水、"
              "不画功臣,只画书案、书架、笔墨与古器。为什么?因为对两班士大夫来说,书房就是身份,"
              "收藏就是人格。请逐扇寻找:哪一件古青铜器是仿汉的?哪一卷书是打开的?"
              "打开的那卷,才是画家真正想让你看的。",
        "en": "This ten-panel folding screen by Korean artist Yi Taek-gyun is a chaekgado — ‘pictures of "
              "bookshelves’. The genre emerged in the late 1700s and flourished among Joseon scholar-"
              "officials: no landscapes, no heroes — only desks, shelves, brushes and ancient bronzes. "
              "Why? For the yangban, the study was the identity and the collection was the person. Panel "
              "by panel, find the archaic bronze and the one opened scroll. The opened one is what the "
              "painter truly wanted you to see.",
    },
}


def strip_html(text):
    if not text:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 10), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--metadata", default="/tmp/cle1000.json")
    ap.add_argument("--images", default="/tmp/cle_images")
    args = ap.parse_args()

    repo = Path(args.repo_root).resolve()
    pack = repo / "packs" / "public" / "cleveland"
    for sub in ("media", "narrative/zh", "narrative/en", "licenses"):
        (pack / sub).mkdir(parents=True, exist_ok=True)

    data = json.loads(Path(args.metadata).read_text())
    img_dir = Path(args.images)
    entries = {}
    catalog = []
    missing = []

    for a in data:
        acc = a["accession_number"]
        creditline = a.get("creditline") or "Unattributed gift"
        attribution = f"{creditline}. {ATTRIBUTION_SUFFIX}"
        web = (a.get("images") or {}).get("web") or {}
        url = web.get("url")
        ext = Path(url).suffix if url else ".jpg"
        src = img_dir / (Path(url).name if url else acc + ext)
        if src.is_file():
            dst = pack / "media" / (acc + ext)
            shutil.copyfile(src, dst)
            media_entry = {
                "license": "CC0",
                "attribution": attribution,
                "sha256": sha256_file(dst),
                "source": url,
            }
        else:
            missing.append(acc)
            media_entry = {
                "license": "CC0",
                "attribution": attribution,
                "url": url,
                "source": url,
                "note": "url-form descriptor; image not local in this pack build",
            }
        media_rel = f"media/{acc}{ext}"
        entries[media_rel] = media_entry

        artists = [c.get("description") for c in a.get("creators") or []
                   if c.get("role") == "artist" and c.get("use_in_caption")]
        catalog.append({
            "artwork_id": a["id"],
            "accession_number": acc,
            "title": a.get("title"),
            "alt_titles": a.get("alternate_titles"),
            "artists": artists,
            "culture": a.get("culture"),
            "period": a.get("period"),
            "creation_date": a.get("creation_date"),
            "technique": a.get("technique"),
            "support_materials": a.get("support_materials"),
            "department": a.get("department"),
            "type": a.get("type"),
            "measurements": a.get("measurements"),
            "description": strip_html(a.get("description")),
            "creditline": a.get("creditline"),
            "legal_status": a.get("legal_status"),
            "cma_url": a.get("url"),
            "media": media_rel if src.is_file() else {"url": url},
        })

    # catalog leaf
    catalog_path = pack / "narrative" / "catalog.json"
    catalog_path.write_text(json.dumps({"source": "Cleveland Museum of Art Open Access API",
                                        "query": "?cc0=1&has_image=1",
                                        "count": len(catalog),
                                        "artworks": catalog}, ensure_ascii=False, indent=1) + "\n")
    entries["narrative/catalog.json"] = {
        "license": "CC0",
        "attribution": "Metadata: Cleveland Museum of Art Open Access API. Selection & packaging: OpenMuseum.",
    }

    # bilingual docent texts for 10 exhibits + routes
    stops = []
    for acc, texts in NARRATIVE.items():
        for lang, body in texts.items():
            fp = pack / "narrative" / lang / f"{acc}.md"
            fp.write_text(body.strip() + "\n")
            entries[f"narrative/{lang}/{acc}.md"] = {
                "license": "CC0",
                "attribution": "Docent text: OpenMuseum, derived from Cleveland Museum of Art Open Access metadata (CC0).",
            }
        stops.append({
            "artwork": acc,
            "narrative": {"zh": f"zh/{acc}.md", "en": f"en/{acc}.md"},
        })
    routes = {
        "routes": [{
            "id": "highlights-10",
            "title": {"zh": "十件头图·跨部门速览", "en": "Ten Headline Works, a Cross-Department Sweep"},
            "stops": stops,
        }]
    }
    routes_path = pack / "narrative" / "routes.json"
    routes_path.write_text(json.dumps(routes, ensure_ascii=False, indent=1) + "\n")
    entries["narrative/routes.json"] = {
        "license": "custom",
        "attribution": "Route curation: OpenMuseum S1.",
        "note": "OpenMuseum-authored route structure; freely reusable within MDP packs.",
    }

    # licenses index
    lidx = pack / "licenses" / "index.json"
    lidx.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=1) + "\n")

    # manifest (media digest computed by the validator's algorithm)
    lines = sorted(f"{p}:{e['sha256'].split(':')[-1]}"
                   for p, e in entries.items() if p.startswith("media/") and e.get("sha256"))
    digest = "sha256:" + hashlib.sha256("\n".join(lines).encode()).hexdigest()
    manifest = {
        "mdp": "0.1.0",
        "pack_id": "dev.openmuseum.cleveland",
        "museum": {
            "id": "cleveland",
            "name": "Cleveland Museum of Art",
            "name_zh": "克利夫兰艺术博物馆",
            "location": {"geo": {"type": "Point", "coordinates": [-81.6316, 41.5086]}},
            "contact": "https://www.clevelandart.org",
            "tier": "public",
        },
        "versions": {"content": CONTENT_DATE, "media": digest},
        "capabilities": {"serves": ["mdv.baseline"]},
        "media_profile": {"iiif": True, "storage": "file"},
        "languages": ["zh", "en"],
        "license_policy": {
            "default": "CC0",
            "per_item_map": "licenses/index.json",
            "attribution": ATTRIBUTION_SUFFIX,
            "redistribution": "allowed",
        },
    }
    (pack / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"built {pack}: {len(catalog)} artworks, {len(missing)} url-form, digest {digest}")


if __name__ == "__main__":
    main()