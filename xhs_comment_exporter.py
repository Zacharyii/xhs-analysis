#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Browser-assisted Xiaohongshu comment exporter.

This script intentionally uses a visible browser and a persistent profile so the
operator can log in and handle platform prompts manually. It does not bypass
CAPTCHA, fingerprinting, or access controls.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


EXPAND_TEXT_PATTERNS = (
    "展开",
    "更多",
    "查看更多",
    "查看全部",
    "条回复",
)

STOP_TEXT_PATTERNS = (
    "验证码",
    "验证",
    "安全验证",
    "请先登录",
    "登录后",
    "操作频繁",
    "访问过于频繁",
    "环境异常",
)

COMMENT_ROOT_SELECTORS = (
    ".comment-item",
    "[class*='comment-item']",
    "[class*='CommentItem']",
    "[class*='note-comment']",
    "[class*='commentItem']",
)


@dataclass(frozen=True)
class Comment:
    id: str
    level: int
    author: str
    content: str
    time_text: str
    like_text: str
    raw_text: str
    source_url: str
    scraped_at: str


def compact_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def stable_id(parts: Iterable[str]) -> str:
    payload = "\n".join(parts)
    return hashlib.sha1(payload.encode("utf-8", errors="ignore")).hexdigest()[:16]


def human_pause(min_seconds: float, max_seconds: float) -> None:
    time.sleep(random.uniform(min_seconds, max_seconds))


def page_text_contains(page: Page, patterns: Iterable[str]) -> str | None:
    try:
        body_text = compact_text(page.locator("body").inner_text(timeout=1500))
    except PlaywrightError:
        return None
    for pattern in patterns:
        if pattern in body_text:
            return pattern
    return None


def first_text(root, selectors: Iterable[str]) -> str:
    for selector in selectors:
        try:
            loc = root.locator(selector).first
            if loc.count() > 0:
                text = compact_text(loc.inner_text(timeout=500))
                if text:
                    return text
        except PlaywrightError:
            continue
    return ""


def extract_comments(page: Page, source_url: str) -> list[Comment]:
    scraped_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    comments: list[Comment] = []
    seen: set[str] = set()

    for selector in COMMENT_ROOT_SELECTORS:
        roots = page.locator(selector)
        try:
            count = roots.count()
        except PlaywrightError:
            count = 0
        if count == 0:
            continue

        for index in range(count):
            root = roots.nth(index)
            try:
                raw_text = compact_text(root.inner_text(timeout=1000))
            except PlaywrightError:
                continue
            if not raw_text:
                continue

            author = first_text(
                root,
                (
                    "[class*='author']",
                    "[class*='user']",
                    "[class*='name']",
                    "[class*='nickname']",
                ),
            )
            content = first_text(
                root,
                (
                    "[class*='content']",
                    "[class*='text']",
                    "[class*='desc']",
                    "p",
                ),
            )
            time_text = first_text(root, ("[class*='time']", "[class*='date']"))
            like_text = first_text(root, ("[class*='like']", "[class*='count']"))

            if not content:
                content = raw_text

            level = 1
            try:
                class_name = root.get_attribute("class") or ""
                if any(token in class_name.lower() for token in ("sub", "reply", "child")):
                    level = 2
            except PlaywrightError:
                pass

            comment_id = stable_id((author, content, time_text, raw_text))
            if comment_id in seen:
                continue
            seen.add(comment_id)
            comments.append(
                Comment(
                    id=comment_id,
                    level=level,
                    author=author,
                    content=content,
                    time_text=time_text,
                    like_text=like_text,
                    raw_text=raw_text,
                    source_url=source_url,
                    scraped_at=scraped_at,
                )
            )

        if comments:
            break

    return comments


def click_expand_buttons(page: Page, min_delay: float, max_delay: float) -> int:
    clicked = 0
    candidates = page.locator(
        "button, a, span, div",
        has_text=re.compile("|".join(re.escape(t) for t in EXPAND_TEXT_PATTERNS)),
    )
    try:
        count = min(candidates.count(), 80)
    except PlaywrightError:
        return 0

    for index in range(count):
        loc = candidates.nth(index)
        try:
            text = compact_text(loc.inner_text(timeout=300))
            if not text or not any(pattern in text for pattern in EXPAND_TEXT_PATTERNS):
                continue
            if len(text) > 40:
                continue
            if any(block in text for block in ("收起", "取消", "登录")):
                continue
            if not loc.is_visible(timeout=300):
                continue
            loc.scroll_into_view_if_needed(timeout=1000)
            human_pause(min_delay, max_delay)
            loc.click(timeout=1000)
            clicked += 1
        except PlaywrightError:
            continue
    return clicked


def scroll_comment_area(page: Page) -> None:
    page.mouse.wheel(0, random.randint(650, 1100))


def save_jsonl(path: Path, comments: list[Comment]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for comment in comments:
            f.write(json.dumps(asdict(comment), ensure_ascii=False) + "\n")


def save_csv(path: Path, comments: list[Comment]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(asdict(comments[0]).keys()) if comments else [field.name for field in Comment.__dataclass_fields__.values()]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for comment in comments:
            writer.writerow(asdict(comment))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导出小红书网页版帖子评论")
    parser.add_argument("url", help="小红书帖子 URL")
    parser.add_argument("--output", default="", help="输出文件，默认 outputs/xhs_comments_时间.jsonl")
    parser.add_argument("--csv", action="store_true", help="同时导出 CSV 文件")
    parser.add_argument("--profile-dir", default="browser-profile", help="浏览器持久资料目录")
    parser.add_argument("--max-scrolls", type=int, default=80, help="最多滚动轮次")
    parser.add_argument("--idle-rounds", type=int, default=8, help="连续无新增评论后停止")
    parser.add_argument("--min-delay", type=float, default=1.2, help="操作间隔下限秒")
    parser.add_argument("--max-delay", type=float, default=3.5, help="操作间隔上限秒")
    parser.add_argument("--wait-login", type=int, default=60, help="打开页面后等待手动登录/检查的秒数")
    parser.add_argument("--channel", default="chrome", help="浏览器通道，默认 chrome；失败时可改 chromium")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output = Path(args.output) if args.output else Path("outputs") / f"xhs_comments_{timestamp}.jsonl"

    if args.min_delay <= 0 or args.max_delay < args.min_delay:
        print("参数错误：--max-delay 必须大于等于 --min-delay", file=sys.stderr)
        return 2

    all_comments: dict[str, Comment] = {}
    idle_count = 0

    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                user_data_dir=args.profile_dir,
                channel=args.channel,
                headless=False,
                viewport={"width": 1280, "height": 900},
                locale="zh-CN",
            )
        except PlaywrightError as exc:
            print(f"启动 {args.channel} 失败：{exc}", file=sys.stderr)
            print("可尝试：python -m playwright install chromium 后加 --channel chromium", file=sys.stderr)
            return 1

        page = context.pages[0] if context.pages else context.new_page()
        try:
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            print(f"已打开页面。请在 {args.wait_login} 秒内手动登录、关闭弹窗或完成必要检查。")
            time.sleep(args.wait_login)

            for round_index in range(1, args.max_scrolls + 1):
                stop_reason = page_text_contains(page, STOP_TEXT_PATTERNS)
                if stop_reason:
                    print(f"检测到需要人工处理或应停止的页面提示：{stop_reason}")
                    print("为避免账号风险，脚本已停止。你可以处理后重新运行。")
                    break

                clicked = click_expand_buttons(page, args.min_delay, args.max_delay)
                comments = extract_comments(page, args.url)
                before = len(all_comments)
                for comment in comments:
                    all_comments[comment.id] = comment
                added = len(all_comments) - before
                print(
                    f"轮次 {round_index}/{args.max_scrolls}: "
                    f"新增 {added}，累计 {len(all_comments)}，点击展开 {clicked}"
                )

                if added == 0 and clicked == 0:
                    idle_count += 1
                else:
                    idle_count = 0
                if idle_count >= args.idle_rounds:
                    print("连续多轮没有新增评论，停止。")
                    break

                scroll_comment_area(page)
                human_pause(args.min_delay, args.max_delay)

            comments_sorted = list(all_comments.values())
            save_jsonl(output, comments_sorted)
            print(f"JSONL 已保存：{output.resolve()}")
            if args.csv:
                csv_output = output.with_suffix(".csv")
                save_csv(csv_output, comments_sorted)
                print(f"CSV 已保存：{csv_output.resolve()}")
        finally:
            context.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
