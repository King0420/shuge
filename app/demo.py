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

DEMO_BOOKS = [
    {
        "name": "三体", "authors": ["刘慈欣"], "year": "2008", "language": "chinese",
        "extension": "epub", "size": "1.2 MB", "rating": "4.8", "publisher": "重庆出版社",
        "pages": "302", "isbn": "9787536692930", "cover": "/demo/c1.jpg",
        "description": "文化大革命如火如荼进行的同时，军方探寻外星文明的绝秘计划“红岸工程”取得了突破性进展。但在按下发射键的那一刻，历经劫难的叶文洁没有意识到，她彻底改变了人类的命运。\n\n四光年外，“三体文明”正苦苦挣扎——三颗无规则运行的太阳主导下的百余次毁灭与重生逼迫他们逃离母星。而恰在此时，他们接收到了地球发来的信息。在运用超技术锁死地球人的基础科学之后，三体人庞大的宇宙舰队开始向地球进发……",
    },
    {
        "name": "Sapiens: A Brief History of Humankind", "authors": ["Yuval Noah Harari"],
        "year": "2011", "language": "english", "extension": "epub", "size": "8.4 MB",
        "rating": "4.5", "publisher": "Harper", "pages": "443", "isbn": "9780062316097",
        "cover": "/demo/c2.jpg",
        "description": "From a renowned historian comes a groundbreaking narrative of humanity's creation and evolution—a #1 international bestseller—that explores the ways in which biology and history have defined us and enhanced our understanding of what it means to be \"human.\"",
    },
    {
        "name": "人类简史：从动物到上帝", "authors": ["尤瓦尔·赫拉利"], "year": "2014",
        "language": "chinese", "extension": "pdf", "size": "12.6 MB", "rating": "4.6",
        "publisher": "中信出版社", "pages": "440", "isbn": "9787508647357",
        "cover": "/demo/c3.jpg",
        "description": "十万年前，地球上至少有六种不同的人，但今日，世界舞台为什么只剩下我们自己？从认知革命、农业革命，到科学革命、生物科技革命，我们如何登上世界舞台成为万物之灵？",
    },
    {
        "name": "Dune", "authors": ["Frank Herbert"], "year": "1965", "language": "english",
        "extension": "epub", "size": "2.7 MB", "rating": "4.7", "publisher": "Chilton Books",
        "pages": "688", "isbn": "9780441013593", "cover": "/demo/c4.jpg",
        "description": "Set on the desert planet Arrakis, Dune is the story of the boy Paul Atreides, heir to a noble family tasked with ruling an inhospitable world where the only thing of value is the \"spice\" melange—a drug capable of extending life and enhancing consciousness.",
    },
    {
        "name": "百年孤独", "authors": ["加西亚·马尔克斯"], "year": "1967", "language": "chinese",
        "extension": "epub", "size": "1.8 MB", "rating": "4.9", "publisher": "南海出版公司",
        "pages": "360", "isbn": "9787544253994", "cover": "/demo/c5.jpg",
        "description": "《百年孤独》是魔幻现实主义文学的代表作，描写了布恩迪亚家族七代人的传奇故事，以及加勒比海沿岸小镇马孔多的百年兴衰，反映了拉丁美洲一个世纪以来风云变幻的历史。",
    },
    {
        "name": "The Pragmatic Programmer", "authors": ["David Thomas", "Andrew Hunt"],
        "year": "2019", "language": "english", "extension": "pdf", "size": "6.1 MB",
        "rating": "4.6", "publisher": "Addison-Wesley", "pages": "352",
        "isbn": "9780135957059", "cover": "/demo/c6.jpg",
        "description": "The Pragmatic Programmer is one of those rare tech books you'll read, re-read, and read again over the years. Whether you're new to the field or an experienced practitioner, you'll come away with fresh insights each and every time.",
    },
    {
        "name": "1984", "authors": ["George Orwell"], "year": "1949", "language": "english",
        "extension": "mobi", "size": "0.9 MB", "rating": "4.7", "publisher": "Secker & Warburg",
        "pages": "328", "isbn": "9780451524935", "cover": "/demo/c7.jpg",
        "description": "Among the seminal texts of the 20th century, Nineteen Eighty-Four is a rare work that grows more haunting as its futuristic purgatory becomes more real.",
    },
    {
        "name": "代码整洁之道", "authors": ["Robert C. Martin"], "year": "2010",
        "language": "chinese", "extension": "pdf", "size": "15.2 MB", "rating": "4.4",
        "publisher": "人民邮电出版社", "pages": "388", "isbn": "9787115216878",
        "cover": "/demo/c8.jpg",
        "description": "软件质量不但依赖架构及项目管理，而且与代码质量紧密相关。这一点，无论是敏捷开发流派还是传统开发流派，都不得不承认。本书提出一种观念：代码质量与其整洁度成正比。",
    },
    {
        "name": "枪炮、病菌与钢铁", "authors": ["贾雷德·戴蒙德"], "year": "1997",
        "language": "chinese", "extension": "epub", "size": "3.4 MB", "rating": "4.5",
        "publisher": "上海译文出版社", "pages": "480", "isbn": "9787532739233",
        "cover": "/demo/c9.jpg",
        "description": "为什么是欧亚大陆的人征服了美洲与非洲，而不是相反？戴蒙德从地理、生物与环境的角度，给出了一部宏大的人类命运史。",
    },
    {
        "name": "Clean Architecture", "authors": ["Robert C. Martin"], "year": "2017",
        "language": "english", "extension": "epub", "size": "4.2 MB", "rating": "4.5",
        "publisher": "Prentice Hall", "pages": "432", "isbn": "9780134494166",
        "cover": "/demo/c10.jpg",
        "description": "By applying universal rules of software architecture, you can dramatically improve developer productivity throughout the life of any software system.",
    },
    {
        "name": "红楼梦", "authors": ["曹雪芹"], "year": "1791", "language": "chinese",
        "extension": "epub", "size": "2.1 MB", "rating": "4.9", "publisher": "人民文学出版社",
        "pages": "1606", "isbn": "9787020002207", "cover": "/demo/c11.jpg",
        "description": "中国古典四大名著之首。以贾、史、王、薛四大家族的兴衰为背景，以贾宝玉、林黛玉、薛宝钗的爱情婚姻悲剧为主线，描绘了一批举止见识出于须眉之上的闺阁佳人的人生百态。",
    },
    {
        "name": "Thinking, Fast and Slow", "authors": ["Daniel Kahneman"], "year": "2011",
        "language": "english", "extension": "azw3", "size": "3.3 MB", "rating": "4.4",
        "publisher": "Farrar, Straus and Giroux", "pages": "499",
        "isbn": "9780374533557", "cover": "/demo/c12.jpg",
        "description": "In the highly anticipated Thinking, Fast and Slow, Kahneman takes us on a groundbreaking tour of the mind and explains the two systems that drive the way we think.",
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
        return {"books": ALL[:8], "page": 1, "total_pages": 2}
    if kind == "recommended":
        return {"books": ALL[4:10], "page": 1, "total_pages": 1}
    return {"books": ALL[2:12], "page": 1, "total_pages": 1}


DEMO_JOBS = [
    {
        "id": "demo1", "book_id": "1000000:aaaaaaaa0000", "title": "三体",
        "authors": ["刘慈欣"], "cover": "/demo/c1.jpg", "extension": "epub", "size": "1.2 MB",
        "status": "running", "percent": 62.0, "mb_done": "0.8", "mb_total": "1.2",
        "path": "", "error": "", "detail": "", "note": "正在获取下载链接",
        "created": 0, "finished": None,
    },
    {
        "id": "demo2", "book_id": "1000001:aaaaaaaa0001", "title": "Sapiens: A Brief History of Humankind",
        "authors": ["Yuval Noah Harari"], "cover": "/demo/c2.jpg", "extension": "epub", "size": "8.4 MB",
        "status": "done", "percent": 100.0, "mb_done": "8.4", "mb_total": "8.4",
        "path": "C:/Users/Reader/Downloads/Z-Library/Sapiens.epub", "error": "", "detail": "",
        "note": "已保存到下载文件夹", "created": 0, "finished": 0,
    },
]
