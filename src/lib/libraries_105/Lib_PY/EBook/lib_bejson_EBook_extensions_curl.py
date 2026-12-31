"""
Library:         lib_bejson_EBook_extensions_curl.py
Family:          EBook
Module Purpose:  Extension adapter converting parsed web/curl payloads into canonical EBook pages with an optional Tri-Color image carousel.
Architecture:    Extension module layered over lib_bejson_EBook_core and lib_bejson_EBook_renderer without modifying EBook core.
Version:         1.0.0
Release_Version: 350
Date:            2026-12-15
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
RELATIONAL_ID:   a1c2e3f4-5b6d-4789-9a0b-1c2d3e4f5a6b
License:         PolyForm-Noncommercial-1.0.0
Format_Creator: Elton Boehnen
"""

from __future__ import annotations

import html as html_escape_module
from typing import Any, Dict, List

try:
    from .lib_bejson_EBook_core import sanitize_slug
    from .lib_bejson_EBook_renderer import render_subpage_html
except ImportError:
    from lib_bejson_EBook_core import sanitize_slug
    from lib_bejson_EBook_renderer import render_subpage_html


def ebook_ext_build_carousel_html(images_list: List[Dict[str, str]]) -> str:
    """Build a self-contained Tri-Color image carousel HTML/CSS/JS block for EBook pages."""
    if not images_list:
        return ""

    slides_html: List[str] = []
    thumbs_html: List[str] = []
    for slide_idx, image_item in enumerate(images_list):
        safe_src: str = html_escape_module.escape(str(image_item.get("src") or image_item.get("url") or ""))
        safe_alt: str = html_escape_module.escape(str(image_item.get("alt") or safe_src))
        active_cls: str = " active" if slide_idx == 0 else ""
        slides_html.append(
            f'<div class="carousel-slide{active_cls}" data-index="{slide_idx}">'
            f'<img src="{safe_src}" alt="{safe_alt}" loading="lazy" />'
            f'<p class="carousel-caption">{safe_alt}</p></div>'
        )
        thumbs_html.append(
            f'<button class="carousel-thumb{active_cls}" type="button" data-index="{slide_idx}">{slide_idx + 1}</button>'
        )

    return (
        "<style>"
        ".carousel-panel{margin:20px 0;padding:14px;border:2px solid #000000;background:#ffffff;color:#000000;border-radius:0;}"
        ".carousel-header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;}"
        ".carousel-header h2{margin:0;font-size:1.05rem;}"
        ".carousel-controls{display:flex;align-items:center;gap:8px;}"
        ".carousel-controls button,.carousel-thumb{border:1px solid #000000;background:#ffffff;color:#000000;padding:5px 10px;font-weight:700;cursor:pointer;border-radius:0;}"
        ".carousel-thumb.active{background:#DE2626;border-color:#DE2626;color:#ffffff;}"
        ".carousel-stage{border:1px solid #000000;padding:10px;text-align:center;}"
        ".carousel-slide{display:none;}.carousel-slide.active{display:block;}"
        ".carousel-slide img{max-width:100%;max-height:360px;object-fit:contain;display:block;margin:0 auto;}"
        ".carousel-caption{margin:8px 0 0 0;font-size:0.85rem;color:#555555;word-break:break-word;}"
        ".carousel-thumbs{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;}"
        "</style>"
        f'<section class="carousel-panel" aria-label="Image Carousel">'
        f'<div class="carousel-header"><h2>Images ({len(images_list)})</h2>'
        f'<div class="carousel-controls">'
        f'<button id="carousel_prev" type="button">Prev</button>'
        f'<span id="carousel_counter">1 / {len(images_list)}</span>'
        f'<button id="carousel_next" type="button">Next</button>'
        f'</div></div>'
        f'<div class="carousel-stage">{"".join(slides_html)}</div>'
        f'<div class="carousel-thumbs">{"".join(thumbs_html)}</div>'
        f'</section>'
        '<script>(function(){'
        'const slides=Array.from(document.querySelectorAll(".carousel-slide"));'
        'const thumbs=Array.from(document.querySelectorAll(".carousel-thumb"));'
        'const counter=document.getElementById("carousel_counter");'
        'if(!slides.length)return;let idx=0;'
        'function show(nextIdx){idx=(nextIdx+slides.length)%slides.length;'
        'slides.forEach((el,i)=>el.classList.toggle("active",i===idx));'
        'thumbs.forEach((el,i)=>el.classList.toggle("active",i===idx));'
        'if(counter)counter.textContent=(idx+1)+" / "+slides.length;}'
        'document.getElementById("carousel_prev").addEventListener("click",()=>show(idx-1));'
        'document.getElementById("carousel_next").addEventListener("click",()=>show(idx+1));'
        'thumbs.forEach((btn)=>btn.addEventListener("click",()=>show(parseInt(btn.dataset.index,10))));'
        '})();</script>'
    )


def ebook_ext_parsed_html_to_ebook_doc(parsed_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Convert parsed curl/HTML payload into a canonical EBook parsed_doc structure."""
    title_str: str = str(parsed_payload.get("title") or "Mirrored Page")
    source_url: str = str(parsed_payload.get("source_url") or "")
    body_blocks: List[Dict[str, str]] = parsed_payload.get("body_blocks", [])
    links_list: List[Dict[str, Any]] = parsed_payload.get("links", [])

    sections_list: List[Dict[str, Any]] = []
    current_blocks: List[Dict[str, Any]] = []
    if source_url:
        current_blocks.append({"type": "paragraph", "text": f"Source: [{source_url}]({source_url})"})

    current_section: Dict[str, Any] = {
        "title": "Page Content",
        "anchor": "page-content",
        "blocks": current_blocks,
    }

    total_words: int = 0
    for block_item in body_blocks:
        tag_name: str = str(block_item.get("tag", "p")).lower()
        text_val: str = str(block_item.get("text", "")).strip()
        if not text_val:
            continue
        total_words += len(text_val.split())
        if tag_name in ("h1", "h2"):
            if current_section["blocks"]:
                sections_list.append(current_section)
            current_section = {
                "title": text_val,
                "anchor": sanitize_slug(text_val),
                "blocks": [],
            }
        elif tag_name in ("h3", "h4"):
            current_section["blocks"].append({"type": "heading3", "title": text_val})
        elif tag_name == "blockquote":
            current_section["blocks"].append({"type": "blockquote", "text": text_val})
        elif tag_name == "pre":
            current_section["blocks"].append({"type": "code", "content": text_val})
        elif tag_name == "li":
            current_section["blocks"].append({"type": "list_item", "text": text_val})
        else:
            current_section["blocks"].append({"type": "paragraph", "text": text_val})

    if current_section["blocks"]:
        sections_list.append(current_section)

    if links_list:
        link_blocks: List[Dict[str, Any]] = []
        for link_item in links_list:
            href_str: str = str(link_item.get("url", ""))
            label_str: str = str(link_item.get("label") or href_str)
            scope_str: str = "EXT" if link_item.get("is_external") else "INT"
            link_blocks.append({"type": "list_item", "text": f"[{scope_str}] [{label_str}]({href_str})"})
        sections_list.append(
            {
                "title": f"Harvested Links ({len(links_list)})",
                "anchor": "harvested-links",
                "blocks": link_blocks,
            }
        )

    reading_mins: int = max(1, total_words // 200)
    return {
        "title": title_str,
        "word_count": total_words,
        "reading_time_minutes": reading_mins,
        "sections": sections_list,
    }


def ebook_ext_render_mirror_page(
    parsed_payload: Dict[str, Any],
    theme: str = "light",
) -> str:
    """Render parsed curl/HTML payload through EBook's canonical render_subpage_html + optional carousel."""
    ebook_doc: Dict[str, Any] = ebook_ext_parsed_html_to_ebook_doc(parsed_payload)
    page_slug: str = sanitize_slug(ebook_doc.get("title", "mirror"))
    rendered_html: str = render_subpage_html(
        parsed_doc=ebook_doc,
        slug=page_slug,
        current_index=1,
        total_count=1,
        taxonomy="mirror",
        relative_hub_path="index.html",
        relative_taxonomy_path="index.html",
        theme=theme,
    )
    images_list: List[Dict[str, str]] = parsed_payload.get("images", [])
    if images_list:
        carousel_block: str = ebook_ext_build_carousel_html(images_list)
        if "</main>" in rendered_html:
            rendered_html = rendered_html.replace("</main>", f"{carousel_block}\n</main>", 1)
        elif "</body>" in rendered_html:
            rendered_html = rendered_html.replace("</body>", f"{carousel_block}\n</body>", 1)
    return rendered_html


__all__ = [
    "ebook_ext_build_carousel_html",
    "ebook_ext_parsed_html_to_ebook_doc",
    "ebook_ext_render_mirror_page",
]
