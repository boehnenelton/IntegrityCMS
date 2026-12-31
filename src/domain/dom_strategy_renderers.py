# Domains: [global, python, data_bejson, branding, libraries_105]
"""
Tier 3 Domain: Polymorphic Archetype Strategy Renderers (Decomposed & Hardened).
Transforms read-only MFDB v1.40 snapshot dicts into static HTML route outputs
using allowlisted, confined BEHTML templates, sanitized URLs/HTML, and per-page rel_prefix.
Zero Flask imports permitted in this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.domain.dom_card_renderer import render_feed_card
from src.domain.dom_docs_renderer import DocumentRenderer
from src.domain.dom_render_context import (
    BuildContext,
    TAXONOMY_SKELETONS,
    rel_prefix_for,
    render_sanitized_body,
)
from src.domain.dom_routes import editorial_page_route
from src.domain.dom_videos import (
    VIDEO_GRID_PAGE_SIZE,
    VIDEO_SOURCE_LABELS,
    decode_video_metadata,
    normalize_video_hero_mode,
    normalize_video_source_type,
    normalize_video_visibility,
    parse_editorial_featured_videos,
    render_editorial_featured_video_html,
    render_media_asset_featured_video_html,
    render_video_feed_pagination_html,
    render_video_hero_html,
    render_video_player_html,
    render_video_tabs_html,
    render_video_tags_html,
    resolve_main_feed_video,
)
from src.domain.dom_security import (
    escape_user_text,
    is_published_status,
    safe_int,
    sanitize_slug,
    sanitize_url,
)
from src.domain.dom_seo_generator import resolve_public_base_url
from src.domain.dom_token_engine import render_template
from src.domain.dom_widgets import render_page_widget_slot
from src.infra.inf_time import (
    effective_page_timestamp,
    format_pacific_date,
    format_pacific_display_timestamp,
    pacific_sort_key,
)
from src.infra.inf_schema_fields import FIELDS


class EditorialRenderer:
    """Renders PageRecord items (blog posts, pages, articles) and /blog/index.html."""

    def render(self, build_ctx: BuildContext, pages: List[Dict[str, Any]]) -> Dict[str, str]:
        """Render EditorialRenderer."""
        outputs: Dict[str, str] = {}
        feed_cards: List[str] = []
        published = sorted(
            [page for page in pages if is_published_status(page.get(FIELDS.PAGE_STATUS))],
            key=lambda page_item: pacific_sort_key(effective_page_timestamp(page_item)),
            reverse=True,
        )

        for page_record in published:
            out_rel, rendered_html, card_html = self._render_single_page(build_ctx, page_record, published)
            outputs[out_rel] = rendered_html
            if card_html:
                feed_cards.append(card_html)

        editorial_cats = sorted(
            [
                cat
                for cat in build_ctx.categories_by_uuid.values()
                if cat.get(FIELDS.CAT_ACTIVE, True)
                    and (cat.get(FIELDS.CAT_ARCHETYPE_ID) or "editorial").strip().lower() == "editorial"
            ],
            key=lambda cat: (safe_int(cat.get(FIELDS.CAT_ORDER), 0), (cat.get(FIELDS.CAT_NAME) or "").lower()),
        )
        cat_pills = ['<a class="becss-pill is-active" href="index.html">All</a>']
        for cat in editorial_cats:
            cat_slug = sanitize_slug(cat.get(FIELDS.CAT_SLUG), fallback=sanitize_slug(cat[FIELDS.RECORD_UUID]))
            cat_pills.append(
                f'<a class="becss-pill" href="../category/{cat_slug}/index.html">'
                f'{escape_user_text(cat.get(FIELDS.CAT_NAME) or "")}</a>'
            )
        cat_bar_html = f'<nav class="becss-pills" aria-label="Categories">{"".join(cat_pills)}</nav>'

        feed_tokens = build_ctx.base_tokens("../", "Editorial Feed")
        feed_tokens.update(
            {
                "FEED_TITLE": "Editorial Feed",
                "BREADCRUMBS": '<a href="../index.html">Home</a> / Blog',
                "CATEGORY_PILLS": cat_bar_html,
                "FEED_CARDS": "\n".join(feed_cards),
                "PAGINATION": "",
            }
        )
        outputs["blog/index.html"] = render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["editorial"]["feed"]),
            feed_tokens,
            strict=True
        )
        return outputs

    @staticmethod
    def _build_related_cards(
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        published_pages: List[Dict[str, Any]],
        rel_prefix: str,
    ) -> str:
        """Build related cards."""
        cat_uuid = page_record.get(FIELDS.PAGE_CAT_UUID_FK)
        if not cat_uuid:
            return ""
        current_uuid = page_record.get(FIELDS.RECORD_UUID)
        siblings = [
            item
            for item in published_pages
            if item.get(FIELDS.RECORD_UUID) != current_uuid and item.get(FIELDS.PAGE_CAT_UUID_FK) == cat_uuid
        ][:3]
        if not siblings:
            return ""
        cat_slug = build_ctx.category_slug(cat_uuid)
        cat_name = build_ctx.category_name(cat_uuid)
        cards: List[str] = []
        for sibling in siblings:
            sib_type = (sibling.get(FIELDS.PAGE_TYPE) or "blog").strip().lower()
            sib_dir = "page" if sib_type == "page" else "blog"
            sib_slug = sanitize_slug(sibling.get(FIELDS.PAGE_SLUG), fallback=sanitize_slug(sibling[FIELDS.RECORD_UUID]))
            cards.append(
                render_feed_card(
                    title=sibling.get(FIELDS.PAGE_TITLE) or "",
                    href=editorial_page_route(sib_dir, cat_slug, sib_slug, rel_prefix=rel_prefix),
                    category_label=cat_name,
                    excerpt=sibling.get(FIELDS.PAGE_EXCERPT) or "",
                    featured_asset_filename=build_ctx.asset_filename(sibling.get(FIELDS.PAGE_FEATURED_ASSET_FK)),
                    theme_name=build_ctx.theme_name,
                    rel_prefix=rel_prefix,
                    author_name=build_ctx.author_name(build_ctx.effective_author_uuid(sibling)),
                    timestamp_iso=effective_page_timestamp(sibling),
                )
            )
        return "\n".join(cards)

    @staticmethod
    def _build_category_crumb(
        build_ctx: BuildContext,
        cat_uuid: Optional[str],
        cat_slug: str,
        cat_name: str,
        rel_prefix: str,
    ) -> str:
        """Build category crumb."""
        if cat_uuid and cat_uuid in build_ctx.categories_by_uuid:
            return f'<a href="{rel_prefix}category/{cat_slug}/index.html">{escape_user_text(cat_name)}</a>'
        return "Uncategorized"

    @staticmethod
    def _build_author_byline(build_ctx: BuildContext, page_record: Dict[str, Any], rel_prefix: str) -> str:
        """Build author byline."""
        author = build_ctx.authors_by_uuid.get(build_ctx.effective_author_uuid(page_record) or "")
        parts: List[str] = []
        if author and author.get(FIELDS.AUTHOR_DISPLAY_NAME):
            author_slug = build_ctx.author_slug(author[FIELDS.RECORD_UUID])
            parts.append(f'<a href="{rel_prefix}author/{author_slug}/index.html">'
            f'{escape_user_text(author[FIELDS.AUTHOR_DISPLAY_NAME])}</a>')
        else:
            parts.append("<span>Author</span>")
        ts_raw = effective_page_timestamp(page_record)
        display_ts = format_pacific_display_timestamp(ts_raw)
        if display_ts:
            iso_date = format_pacific_date(ts_raw)[0]
            parts.append(f'<time datetime="{escape_user_text(iso_date, quote=True)}" '
            f'title="{escape_user_text(display_ts, quote=True)}">{escape_user_text(display_ts)}</time>')
        return " &middot; ".join(parts)

    @staticmethod
    def _is_public_base_url(base_url: str) -> bool:
        """Return whether public base url."""
        return resolve_public_base_url(base_url) is not None

    @classmethod
    def _build_meta_head_tags(
        cls,
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        out_rel: str,
        rel_prefix: str,
    ) -> str:
        """Build meta head tags."""
        base_url = (build_ctx.base_url or "").strip().rstrip("/")
        is_public = cls._is_public_base_url(base_url)
        canonical_href = f"{base_url}/{out_rel}" if is_public else f"{rel_prefix}{out_rel}"
        rss_href = f"{base_url}/feed.xml" if is_public else f"{rel_prefix}feed.xml"
        explicit_og = (
            build_ctx.asset_filename(page_record.get(FIELDS.PAGE_OG_ASSET_FK))
            or build_ctx.asset_filename(page_record.get(FIELDS.PAGE_FEATURED_ASSET_FK))
        )
        theme_key = "light" if (build_ctx.theme_name or "").strip().lower() == "light" else "dark"
        is_ext_og = bool(explicit_og and str(explicit_og).strip().lower().startswith(("https://", "http://")))
        og_rel = (
            escape_user_text(sanitize_url(str(explicit_og).strip(), allow_relative=False, default=""))
            if is_ext_og
            else (f"assets/{escape_user_text(explicit_og)}" if explicit_og
                else f"assets/branding/feed_img_{theme_key}.webp")
        )
        page_type = (page_record.get(FIELDS.PAGE_TYPE) or "blog").strip().lower()
        og_type = "website" if page_type == "page" else "article"
        title_esc = escape_user_text(page_record.get(FIELDS.PAGE_TITLE) or build_ctx.site_title)
        desc_esc = escape_user_text(page_record.get(FIELDS.PAGE_EXCERPT) or build_ctx.site_description)
        site_esc = escape_user_text(build_ctx.site_title)
        tags = [
            f'<link rel="alternate" type="application/rss+xml" title="{site_esc} '
            f'RSS" href="{escape_user_text(rss_href)}">',
            f'<meta property="og:type" content="{og_type}">',
            f'<meta property="og:title" content="{title_esc}">',
            f'<meta property="og:description" content="{desc_esc}">',
        ]
        if is_public:
            tags.insert(0, f'<link rel="canonical" href="{escape_user_text(canonical_href)}">')
            tags.append(f'<meta property="og:url" content="{escape_user_text(canonical_href)}">')
            og_full = og_rel if is_ext_og else f"{escape_user_text(base_url)}/{og_rel}"
            if og_full:
                tags.append(f'<meta property="og:image" content="{og_full}">')
        tags.append('<meta name="twitter:card" content="summary_large_image">')
        return "\n  ".join(tags)

    @staticmethod
    def _build_editorial_featured_video(build_ctx: BuildContext, page_uuid: str, rel_prefix: str) -> str:
        """Build editorial featured video."""
        mapping = parse_editorial_featured_videos(build_ctx.site_config.get("editorial_featured_videos_json"))
        target_ref = mapping.get(str(page_uuid or "").strip(), "")
        if not target_ref:
            return ""
        extra_hosts = str(build_ctx.site_config.get("video_embed_hosts", ""))
        if target_ref.startswith("asset:"):
            asset_rec = build_ctx.assets_by_uuid.get(target_ref[6:])
            asset_url = str((asset_rec or {}).get(FIELDS.ASSET_FILENAME) or "").strip()
            if asset_rec and asset_url not in build_ctx.private_video_urls:
                return render_media_asset_featured_video_html(asset_rec, rel_prefix, extra_embed_hosts=extra_hosts)
            return ""
        clean_vid_uuid = target_ref[6:] if target_ref.startswith("video:") else target_ref
        for entry in build_ctx.videos_by_slug.values():
            if str((entry.get("record") or {}).get(FIELDS.RECORD_UUID) or "") == clean_vid_uuid:
                return render_editorial_featured_video_html(entry, rel_prefix, extra_embed_hosts=extra_hosts)
        return ""

    @staticmethod
    def _build_page_hero_html(feat_fname: Optional[str], page_title: str, rel_prefix: str) -> str:
        """Build the optional hero image HTML for an editorial page or post."""
        if not feat_fname:
            return ""
        hero_src = (
            sanitize_url(feat_fname, allow_relative=False, default="")
            if feat_fname.lower().startswith(("https://", "http://"))
            else f"{rel_prefix}assets/{feat_fname}"
        )
        if not hero_src:
            return ""
        return (
            f'<img src="{escape_user_text(hero_src, quote=True)}" '
            f'alt="{escape_user_text(page_title)}">'
        )

    @classmethod
    def _render_single_page(
        cls,
        build_ctx: BuildContext,
        page_record: Dict[str, Any],
        published_pages: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[str, str, str]:
        """Render single page."""
        page_type = (page_record.get(FIELDS.PAGE_TYPE) or "blog").strip().lower()
        cat_slug = build_ctx.category_slug(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
        cat_name = build_ctx.category_name(page_record.get(FIELDS.PAGE_CAT_UUID_FK))
        fallback_slug = sanitize_slug(page_record[FIELDS.RECORD_UUID])
        page_slug = sanitize_slug(page_record.get(FIELDS.PAGE_SLUG), fallback=fallback_slug)
        out_rel = editorial_page_route("page" if page_type == "page" else "blog", cat_slug, page_slug)
        rel_prefix = rel_prefix_for(out_rel)
        feat_fname = build_ctx.asset_filename(page_record.get(FIELDS.PAGE_FEATURED_ASSET_FK))
        hero_html = cls._build_page_hero_html(feat_fname, page_record.get(FIELDS.PAGE_TITLE, ""), rel_prefix)
        byline = cls._build_author_byline(build_ctx, page_record, rel_prefix)
        project = build_ctx.projects_by_uuid.get(page_record.get(FIELDS.PAGE_PROJECT_UUID_FK) or "")
        project_strip = (
            f'<a class="becss-pill" href="{rel_prefix}projects/'
            f'{build_ctx.project_slug(project[FIELDS.RECORD_UUID])}/index.html">'
            f'{escape_user_text(project[FIELDS.PROJECT_TITLE])}</a>'
            if project else ""
        )
        default_tpl = (
            "scaffold_content_page.html" if page_type == "page"
            else build_ctx.slots.get("article_slot", "scaffold_blog_post.html")
        )
        tpl_name = page_record.get(FIELDS.PAGE_TEMPLATE_KEY) or default_tpl
        tokens = build_ctx.base_tokens(rel_prefix, page_record.get(FIELDS.PAGE_EXCERPT) or "")
        cat_uuid = page_record.get(FIELDS.PAGE_CAT_UUID_FK)
        cat_crumb = cls._build_category_crumb(build_ctx, cat_uuid, cat_slug, cat_name, rel_prefix)
        related_html = cls._build_related_cards(build_ctx, page_record, published_pages or [], rel_prefix)
        tokens.update(
            {
                "BREADCRUMBS": (
                    f'<a href="{rel_prefix}index.html">Home</a> / '
                    f'<a href="{rel_prefix}blog/index.html">Blog</a> / {cat_crumb}'
                ),
                "PAGE_TITLE": escape_user_text(page_record.get(FIELDS.PAGE_TITLE) or ""),
                "AUTHOR_BYLINE": byline,
                "HERO_MEDIA": hero_html + cls._build_editorial_featured_video(
                    build_ctx,
                    page_record[FIELDS.RECORD_UUID],
                    rel_prefix
                ),
                "PROJECT_STRIP": project_strip,
                "PAGE_BODY": render_sanitized_body(build_ctx, page_record[FIELDS.RECORD_UUID], rel_prefix=rel_prefix),
                "POST_BELOW_WIDGET": render_page_widget_slot(
                    "page_below" if page_type == "page" else "post_below",
                    build_ctx,
                    page_title=page_record.get(FIELDS.PAGE_TITLE) or "",
                    page_rel_path=out_rel,
                    rel_prefix=rel_prefix,
                ),
                "RELATED_CARDS": related_html,
                "META_HEAD_TAGS": cls._build_meta_head_tags(build_ctx, page_record, out_rel, rel_prefix),
            }
        )
        rendered_html = render_template(build_ctx.load_template(tpl_name), tokens, strict=True)
        card_html = "" if page_type == "page" else render_feed_card(
            title=page_record.get(FIELDS.PAGE_TITLE) or "", href=f"../{out_rel}", category_label=cat_name,
            excerpt=page_record.get(FIELDS.PAGE_EXCERPT) or "", featured_asset_filename=feat_fname,
            theme_name=build_ctx.theme_name, rel_prefix="../",
            author_name=build_ctx.author_name(page_record.get(FIELDS.PAGE_AUTHOR_UUID_FK)),
            timestamp_iso=effective_page_timestamp(page_record),
        )
        return out_rel, rendered_html, card_html




class VideoHubRenderer:
    """Renders ExternalMedia video player pages, hero + 2x2 paginated feed, and visibility controls."""

    def _is_feed_public(self, build_ctx: BuildContext) -> bool:
        """Return whether feed public."""
        raw_flag = str(build_ctx.site_config.get("video_feed_public", "true")).strip().lower()
        return raw_flag not in ("0", "false", "no", "off")

    def _render_video_page(
        self,
        build_ctx: BuildContext,
        entry: Dict[str, Any],
        feed_public: bool,
    ) -> str:
        """Render video page."""
        video_record = entry["record"]
        video_meta = entry["meta"]
        out_rel = entry["out_rel"]
        rel_prefix = rel_prefix_for(out_rel)
        source_key = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
        source_label = VIDEO_SOURCE_LABELS.get(source_key, "Video")
        cat_name = build_ctx.category_name(video_record.get(FIELDS.EXTMEDIA_CAT_UUID_FK))

        embed_html = render_video_player_html(
            video_record=video_record,
            video_meta=video_meta,
            rel_prefix=rel_prefix,
            local_media_filename=entry["local_filename"],
            poster_filename=entry["poster_filename"],
            extra_embed_hosts=str(build_ctx.site_config.get("video_embed_hosts", "")),
        )
        tags_html = render_video_tags_html(video_meta.get("tags") or [])
        dur_str = str(video_record.get(FIELDS.EXTMEDIA_DURATION_FORMATTED) or "")
        linked_proj = build_ctx.projects_by_uuid.get(str(video_meta.get(FIELDS.PROJECT_UUID) or ""))
        proj_pill = (
            '<a class="becss-pill" '
            f'href="{rel_prefix}projects/{build_ctx.project_slug(linked_proj[FIELDS.RECORD_UUID])}/index.html">'
            f'{escape_user_text(linked_proj.get(FIELDS.PROJECT_TITLE) or "Project")}</a>'
            if linked_proj
            else ""
        )
        meta_bar_html = (
            '<div class="becss-video-meta-bar">'
            f'<span class="becss-video-source-badge">{escape_user_text(source_label)}</span>'
            + (f'<span class="becss-pill">{escape_user_text(dur_str)}</span>' if dur_str and dur_str != "00:00" else "")
            + proj_pill
            + tags_html
            + "</div>"
        )
        tabs_html = render_video_tabs_html(video_record, video_meta, category_name=cat_name)
        escaped_video_title = escape_user_text(video_record.get(FIELDS.EXTMEDIA_TITLE) or "")
        if feed_public:
            breadcrumbs_html = (
                f'<a href="{rel_prefix}index.html">Home</a> / '
                f'<a href="{rel_prefix}videos/index.html">Videos</a> / '
                f'<span>{escaped_video_title}</span>'
            )
        else:
            breadcrumbs_html = f'<a href="{rel_prefix}index.html">Home</a> / <span>{escaped_video_title}</span>'

        tokens = build_ctx.base_tokens(rel_prefix, video_record.get(FIELDS.EXTMEDIA_TITLE) or "")
        tokens.update(
            {
                "BREADCRUMBS": breadcrumbs_html,
                "VIDEO_TITLE": escaped_video_title,
                "VIDEO_META_BAR": meta_bar_html,
                "VIDEO_EMBED_HTML": embed_html,
                "VIDEO_TABS_HTML": tabs_html,
                "PLAYLIST_QUEUE": "",
            }
        )
        return render_template(build_ctx.load_template(TAXONOMY_SKELETONS["video_hub"]["page"]), tokens, strict=True)

    def _render_grid_card(self, build_ctx: BuildContext, entry: Dict[str, Any], rel_prefix: str) -> str:
        """Render grid card."""
        video_record = entry["record"]
        video_meta = entry["meta"]
        source_key = normalize_video_source_type(video_record.get(FIELDS.EXTMEDIA_TYPE))
        source_label = VIDEO_SOURCE_LABELS.get(source_key, "Video")
        dur_str = str(video_record.get(FIELDS.EXTMEDIA_DURATION_FORMATTED) or "")
        card_label = f"{source_label} · {dur_str}" if dur_str and dur_str != "00:00" else source_label
        return render_feed_card(
            title=video_record.get(FIELDS.EXTMEDIA_TITLE) or "",
            href=f"{rel_prefix}videos/{entry['slug']}/index.html",
            category_label=card_label,
            excerpt=str(video_meta.get(FIELDS.DESCRIPTION) or "")[:160],
            featured_asset_filename=entry["poster_filename"] or None,
            theme_name=build_ctx.theme_name,
            rel_prefix=rel_prefix,
        )

    def _render_paginated_feed(
        self,
        build_ctx: BuildContext,
        public_entries: List[Dict[str, Any]],
        playlist_pills: str,
    ) -> Dict[str, str]:
        """Render paginated feed."""
        outputs: Dict[str, str] = {}
        hero_mode = normalize_video_hero_mode(build_ctx.site_config.get("video_feed_hero_mode", "latest"))
        featured_uuid = str(build_ctx.site_config.get("video_feed_featured_uuid") or "").strip()
        extra_hosts = str(build_ctx.site_config.get("video_embed_hosts", ""))

        hero_entry, grid_entries = resolve_main_feed_video(
            public_entries,
            hero_mode=hero_mode,
            featured_uuid=featured_uuid,
        )
        total_pages = max(1, (len(grid_entries) + VIDEO_GRID_PAGE_SIZE - 1) // VIDEO_GRID_PAGE_SIZE)
        feed_tpl = build_ctx.load_template(TAXONOMY_SKELETONS["video_hub"]["feed"])

        for page_num in range(1, total_pages + 1):
            out_rel = "videos/index.html" if page_num == 1 else f"videos/page/{page_num}/index.html"
            rel_prefix = rel_prefix_for(out_rel)
            start_offset = (page_num - 1) * VIDEO_GRID_PAGE_SIZE
            page_slice = grid_entries[start_offset : start_offset + VIDEO_GRID_PAGE_SIZE]
            hero_html = (
                render_video_hero_html(hero_entry, rel_prefix, hero_mode=hero_mode, extra_embed_hosts=extra_hosts)
                if (page_num == 1 and hero_entry is not None)
                else ""
            )
            cards_html = "\n".join(self._render_grid_card(build_ctx, item, rel_prefix) for item in page_slice)
            pagination_html = render_video_feed_pagination_html(page_num, total_pages)
            feed_title = "Videos" if page_num == 1 else f"Videos - Page {page_num}"
            crumbs = (
                f'<a href="{rel_prefix}index.html">Home</a> / <span>Videos</span>'
                if page_num == 1
                else f'<a href="{rel_prefix}index.html">Home</a> / <a href="{rel_prefix}videos/index.html">Videos</a>'
                f' / <span>Page {page_num}</span>'
            )
            feed_tokens = build_ctx.base_tokens(rel_prefix, "Video Hub")
            feed_tokens.update(
                {
                    "BREADCRUMBS": crumbs,
                    "FEED_TITLE": feed_title,
                    "PLAYLIST_PILLS": playlist_pills,
                    "VIDEO_HERO_HTML": hero_html,
                    "VIDEO_CARDS": cards_html,
                    "VIDEO_PAGINATION_HTML": pagination_html,
                }
            )
            outputs[out_rel] = render_template(feed_tpl, feed_tokens, strict=True)
        return outputs

    def render(
        self,
        build_ctx: BuildContext,
        videos: List[Dict[str, Any]],
        playlists: List[Dict[str, Any]],
        video_bodies: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, str]:
        """Render VideoHubRenderer."""
        outputs: Dict[str, str] = {}
        bodies_map = video_bodies or {}
        feed_public = self._is_feed_public(build_ctx)
        playlist_pills = "".join(
            f'<span class="becss-pill">{escape_user_text(playlist.get(FIELDS.PLAYLIST_TITLE) or "")}</span>'
            for playlist in playlists
        )
        public_entries: List[Dict[str, Any]] = []

        for video_record in videos:
            rec_uuid = str(video_record[FIELDS.RECORD_UUID])
            video_meta = decode_video_metadata(bodies_map.get(rec_uuid))
            visibility = normalize_video_visibility(video_meta.get("visibility"))
            if visibility == "private":
                continue
            video_slug = sanitize_slug(video_record.get(FIELDS.EXTMEDIA_SLUG), fallback=sanitize_slug(rec_uuid))
            entry = {
                "record": video_record,
                "meta": video_meta,
                "slug": video_slug,
                "out_rel": f"videos/{video_slug}/index.html",
                "poster_filename": build_ctx.asset_filename(video_record.get(FIELDS.EXTMEDIA_THUMB_ASSET_FK)) or "",
                "local_filename": build_ctx.asset_filename(video_meta.get("local_asset_fk")) or "",
            }
            outputs[entry["out_rel"]] = self._render_video_page(build_ctx, entry, feed_public=feed_public)
            if visibility == "public":
                public_entries.append(entry)

        if feed_public:
            outputs.update(self._render_paginated_feed(build_ctx, public_entries, playlist_pills))
        return outputs


class AppsRenderer:
    """Renders StandaloneApp runner pages and /apps/index.html."""

    def render(self, build_ctx: BuildContext, apps: List[Dict[str, Any]]) -> Dict[str, str]:
        """Render AppsRenderer."""
        outputs: Dict[str, str] = {}
        app_cards: List[str] = []

        for app_record in apps:
            app_slug = sanitize_slug(
                app_record.get(FIELDS.APP_SLUG),
                fallback=sanitize_slug(app_record[FIELDS.RECORD_UUID])
            )
            out_rel = f"apps/{app_slug}/index.html"
            rel_prefix = rel_prefix_for(out_rel)
            feat_fname = build_ctx.asset_filename(app_record.get(FIELDS.APP_FEATURED_ASSET_FK))
            entry_clean = Path(app_record.get(FIELDS.APP_ENTRY_FILE) or "index.html").name
            entry_src = f"{rel_prefix}standalone_apps/{app_slug}/{escape_user_text(entry_clean, quote=True)}"

            tokens = build_ctx.base_tokens(rel_prefix, app_record.get(FIELDS.APP_DESCRIPTION) or "")
            escaped_app_name = escape_user_text(app_record.get(FIELDS.APP_NAME) or "")
            tokens.update(
                {
                    "BREADCRUMBS": (
                        f'<a href="{rel_prefix}index.html">Home</a> / '
                        f'<a href="{rel_prefix}apps/index.html">Apps</a> / '
                        f'<span>{escaped_app_name}</span>'
                    ),
                    "APP_NAME": escaped_app_name,
                    "APP_DESCRIPTION": escape_user_text(app_record.get(FIELDS.APP_DESCRIPTION) or ""),
                    "APP_ENTRY_SRC": entry_src,
                }
            )
            outputs[out_rel] = render_template(
                build_ctx.load_template(TAXONOMY_SKELETONS["apps"]["page"]),
                tokens,
                strict=True
            )
            app_cards.append(
                render_feed_card(
                    title=app_record.get(FIELDS.APP_NAME) or "",
                    href=f"{app_slug}/index.html",
                    category_label="App",
                    excerpt=app_record.get(FIELDS.APP_DESCRIPTION) or "",
                    featured_asset_filename=feat_fname,
                    theme_name=build_ctx.theme_name,
                    rel_prefix="../",
                )
            )

        feed_tokens = build_ctx.base_tokens("../", "Standalone Apps")
        feed_tokens.update(
            {
                "BREADCRUMBS": '<a href="../index.html">Home</a> / <span>Apps</span>',
                "FEED_TITLE": "Apps",
                "APP_CARDS": "\n".join(app_cards),
            }
        )
        outputs["apps/index.html"] = render_template(
            build_ctx.load_template(TAXONOMY_SKELETONS["apps"]["feed"]),
            feed_tokens,
            strict=True
        )
        return outputs


STRATEGY_RENDERERS = (EditorialRenderer, DocumentRenderer, VideoHubRenderer, AppsRenderer)

__all__ = [
    "AppsRenderer",
    "BuildContext",
    "DocumentRenderer",
    "EditorialRenderer",
    "TAXONOMY_SKELETONS",
    "VideoHubRenderer",
    "rel_prefix_for",
    "render_sanitized_body",
]
