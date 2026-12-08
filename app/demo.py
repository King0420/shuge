"""Sample payloads so the interface can be previewed without an account."""

from __future__ import annotations

import random

DEMO_PROFILE = {
    "id": "1000001",
    "name": "读书的人",
    "email": "reader@example.com",
    "daily_amount": 3,
    "daily_allowed": 10,
    "daily_remaining": 7,
    "quota_known": True,
    "premium": False,
    "confirmed": True,
}

DEMO_DOMAINS = [
    {"domain": "https://z-lib.gd", "status": "healthy"},
    {"domain": "https://z-lib.fm", "status": "healthy"},
    {"domain": "https://1lib.sk", "status": "healthy"},
]

# 演示数据统一用同一套「三体」例子，封面是本地的真实封面图（app/ui/demo/），
# 断网也能看到完整效果；里面的账号是虚构的 reader@example.com。
DEMO_BOOKS = [
    {
        "name": "三体", "authors": ["刘慈欣"], "year": "2008", "language": "chinese",
        "extension": "epub", "size": "2.5 MB", "rating": "4.9", "publisher": "重庆出版社",
        "pages": "302", "isbn": "9787536692930", "cover": "/demo/c1.jpg",
        "description": "文化大革命如火如荼进行的同时，军方探寻外星文明的绝秘计划“红岸工程”取得了突破性进展。但在按下发射键的那一刻，历经劫难的叶文洁没有意识到，她彻底改变了人类的命运。\n\n四光年外，“三体文明”正苦苦挣扎——三颗无规则运行的太阳主导下的百余次毁灭与重生逼迫他们逃离母星。而恰在此时，他们接收到了地球发来的信息。在运用超技术锁死地球人的基础科学之后，三体人庞大的宇宙舰队开始向地球进发……",
    },
    {
        "name": "三体Ⅱ·黑暗森林", "authors": ["刘慈欣"], "year": "2008", "language": "chinese",
        "extension": "pdf", "size": "20.3 MB", "rating": "4.8", "publisher": "重庆出版社",
        "pages": "477", "isbn": "9787536693968", "cover": "/demo/c2.jpg",
        "description": "三体人的智子锁死了地球的基础科学，人类在绝望中启动“面壁计划”，选出四位面壁者，用完全封闭的思维对抗三体人的全透明监听。三体人则请来“破壁人”，逐一拆解他们的计划。\n\n宇宙就是一座黑暗森林，每个文明都是带枪的猎人。",
    },
    {
        "name": "三体Ⅲ·死神永生", "authors": ["刘慈欣"], "year": "2010", "language": "chinese",
        "extension": "pdf", "size": "25.0 MB", "rating": "4.8", "publisher": "重庆出版社",
        "pages": "513", "isbn": "9787229030933", "cover": "/demo/c3.jpg",
        "description": "云天明送给程心的三个童话，藏着人类最后的生机。在维度打击面前，文明不过是一张薄纸。\n\n“给岁月以文明，而不是给文明以岁月。”",
    },
    {
        "name": "三体全集（共3册）", "authors": ["刘慈欣"], "year": "2018", "language": "chinese",
        "extension": "epub", "size": "1.4 MB", "rating": "4.9", "publisher": "重庆出版社",
        "pages": "1264", "isbn": "9787229056056", "cover": "/demo/c4.jpg",
        "description": "《地球往事》三部曲合集：《三体》《黑暗森林》《死神永生》。\n\n从红岸基地的一次发射开始，到宇宙归零的尽头。一次看完刘慈欣的整个宇宙。",
    },
    {
        "name": "球状闪电", "authors": ["刘慈欣"], "year": "2019", "language": "chinese",
        "extension": "mobi", "size": "863 KB", "rating": "4.7", "publisher": "四川科学技术出版社",
        "pages": "320", "isbn": "9787536455382", "cover": "/demo/c5.jpg",
        "description": "一个孩子在生日夜目睹球状闪电把父母烧成灰烬，从此一生追问它的本质。多年后，他与林云一起，把这种毁灭性的自然现象变成了武器。\n\n没有《球状闪电》，就没有后来的《三体》。",
    },
    {
        "name": "超新星纪元", "authors": ["刘慈欣"], "year": "2016", "language": "chinese",
        "extension": "epub", "size": "440 KB", "rating": "4.6", "publisher": "重庆出版社",
        "pages": "288", "isbn": "9787511360823", "cover": "/demo/c6.jpg",
        "description": "超新星爆发后，地球上所有成年人将在一年内死去。孩子们接管了世界，用游戏的方式治理国家，也把战争变成了游戏。\n\n刘慈欣最早的长篇，也是他所有“孩子气”想象的起点。",
    },
    {
        "name": "乡村教师", "authors": ["刘慈欣"], "year": "2012", "language": "chinese",
        "extension": "epub", "size": "694 KB", "rating": "4.7", "publisher": "长江文艺出版社",
        "pages": "240", "isbn": "9787535458667", "cover": "/demo/c7.jpg",
        "description": "黄土高原上，一位乡村教师在生命最后一刻仍在给学生讲牛顿三定律。他不知道，这几句口诀刚刚拯救了地球。",
    },
    {
        "name": "全频带阻塞干扰", "authors": ["刘慈欣"], "year": "2014", "language": "chinese",
        "extension": "epub", "size": "176 KB", "rating": "4.5", "publisher": "山西春秋电子音像出版社",
        "pages": "96", "isbn": "9787537827652", "cover": "/demo/c8.jpg",
        "description": "在全面电子战的战场上，一方用全频带阻塞干扰把双方的通信一起淹没，把高科技战争打回了最原始的形态。",
    },
]


def _decorate(index: int, book: dict) -> dict:
    url_id = f"{1000000 + index}"
    return {
        "id": f"{url_id}:{'a' * 8}{index:04d}",
        "url": f"https://z-lib.gd/book/{url_id}/demo.html",
        **book,
        "quality": "good",
        "categories": "",
        "edition": "",
    }


ALL = [_decorate(i, book) for i, book in enumerate(DEMO_BOOKS)]


def demo_search(query: str, page: int = 1) -> dict:
    lowered = (query or "").lower()
    matched = [
        book for book in ALL
        if lowered in book["name"].lower() or any(lowered in author.lower() for author in book["authors"])
    ]
    if not matched:
        matched = ALL[:]
        random.shuffle(matched)
    return {"books": matched, "page": 1, "total_pages": 1}


def demo_feed(kind: str, page: int = 1) -> dict:
    if kind == "history":
        books = []
        for index, book in enumerate(ALL[:5]):
            item = dict(book)
            item["year"] = "2026"
            item["date"] = f"2026-11-{28 - index:02d} 21:0{index}"
            books.append(item)
        return {"books": books, "page": 1, "total_pages": 1}
    if kind == "favorites":
        return {"books": ALL[:6], "page": 1, "total_pages": 1}
    if kind == "recommended":
        return {"books": ALL[3:], "page": 1, "total_pages": 1}
    return {"books": ALL, "page": 1, "total_pages": 1}


DEMO_JOBS = [
    {
        "id": "demo1", "book_id": "1000000:aaaaaaaa0000", "title": "三体",
        "authors": ["刘慈欣"], "cover": "/demo/c1.jpg", "extension": "epub", "size": "2.5 MB",
        "status": "running", "percent": 62.0, "mb_done": "1.6", "mb_total": "2.5",
        "path": "", "error": "", "detail": "", "note": "正在获取下载链接",
        "created": 0, "finished": None,
    },
    {
        "id": "demo2", "book_id": "1000001:aaaaaaaa0001", "title": "三体Ⅱ·黑暗森林",
        "authors": ["刘慈欣"], "cover": "/demo/c2.jpg", "extension": "pdf", "size": "20.3 MB",
        "status": "done", "percent": 100.0, "mb_done": "20.3", "mb_total": "20.3",
        "path": "C:/Users/Reader/Downloads/Z-Library/三体Ⅱ·黑暗森林.pdf", "error": "", "detail": "",
        "note": "已保存到下载文件夹", "created": 0, "finished": 0,
    },
]
