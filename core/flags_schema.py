# SPDX-License-Identifier: CC0-1.0

"""Key and type specifications for every flags area.

The schemas are the single source of truth for which keys a flags
file may carry and what type each value must have. A file with an
unknown key, a wrong-typed value, or a missing required key fails
validation with the file and key named, so a typo fails the test
suite instead of silently changing behavior at runtime.

A spec is one of:

- A scalar type name: "bool", "int", "number", "str", or "none"
- ("list", item spec) for a list of one item type
- ("map", value spec) for a mapping with arbitrary string keys
- ("union", (spec, ...)) for a value matching any of the specs
- A mapping of key to spec, which requires exactly those keys

Connector kinds scaffolded by the generator start from the generic
connector spec; a connector that grows its own keys gains an exact
spec here, which then takes precedence.
"""

from pathlib import Path

import yaml

from core.config import ROOT

SCHEMAS = {
    "core/common": {
        "wiki_attempts": "int",
        "wiki_timeout_seconds": "number",
        "retry_pause_seconds": "number",
        "curl_attempts": "int",
        "curl_timeout_seconds": "number",
        "download_timeout_seconds": "number",
        "bot_put_throttle_seconds": "number",
        "wiki_batch_size": "int",
        "wiki_list_limit": "int",
        "runtime_batch_size": "int",
        "data_env": "str",
        "data_dir": "str",
        "database_name": "str",
        "cache_env": "str",
        "cache_dir": "str",
        "sources_dir": "str",
        "edit_summaries_path": "str",
        "user_agent_env": "str",
        "bilibili_user_agent_env": "str",
        "wiki_api_env": "str",
        "wiki_username_env": "str",
        "wiki_bot_password_name_env": "str",
        "file_page_title_template": "str",
        "category_page_title_template": "str",
        "category_link_template": "str",
        "category_prefix": "str",
        "file_prefix": "str",
        "record_names": ("list", "str"),
        "pool_prefixes": ("list", "str"),
        "match_record_names": ("list", "str"),
    },
    "core/sigmatch": {
        "switches": {
            "ingest": "bool",
            "match": "bool",
            "cnmatch": "bool",
            "validate": "bool",
            "hash": "bool",
            "score": "bool",
            "stats": "bool",
        },
        "hash_size": "int",
        "score_timeout_seconds": "number",
        "match": {
            "high": "int",
            "medium": "int",
            "rescue": "int",
            "margin": "int",
            "rescue_margin": "int",
            "gif_high": "int",
            "gif_medium": "int",
            "gif_rescue": "int",
            "gif_margin": "int",
            "gif_rescue_margin": "int",
            "rescue_seconds": "int",
        },
        "ingest_attempts": "int",
        "workers": "int",
        "result_limit": "int",
        "busy_timeout_ms": "int",
        "binary_path": "str",
        "binary_env": "str",
    },
    "connectors/bilibili": {
        "api_base": "str",
        "feed_path": "str",
        "detail_path": "str",
        "space_base": "str",
        "post_base": "str",
        "referer": "str",
        "spacing_seconds": "number",
        "transport_attempts": "int",
        "transport_retry_seconds": "number",
        "timeout_seconds": "number",
        "block_codes": ("list", "int"),
        "retry_codes": ("list", "int"),
        "poll_enabled": "bool",
        "backoff_start_seconds": "number",
        "backoff_cap_seconds": "number",
        "poll_retries": "int",
        "poll_pages": "int",
        "blocked_detail_limit": "int",
        "backfill_pages": "int",
        "cn_header_lines": "int",
        "cn_header_series": ("map", "str"),
    },
    "connectors/youtube": {
        "transport_attempts": "int",
        "timeout_seconds": "number",
        "backoff_start_seconds": "number",
        "backoff_cap_seconds": "number",
        "feed_url": "str",
        "channel_id_param": "str",
        "namespaces": ("map", "str"),
        "shorts_marker": "str",
        "fallback_user_agent": "str",
    },
    "connectors/official_news": {
        "label_categories": ("map", "str"),
        "attempts": "int",
        "error_waits_seconds": ("list", "number"),
        "rate_limit_waits_seconds": ("list", "number"),
        "timeout_seconds": "number",
        "news_type_path": "str",
        "news_list_path": "str",
        "news_detail_path_template": "str",
        "news_detail_query_path": "str",
        "post_link_path_template": "str",
    },
    "connectors/google_drive": {
        "download_url": "str",
        "folder_view_url": "str",
        "transport_attempts": "int",
        "timeout_seconds": "number",
        "backoff_start_seconds": "number",
        "backoff_cap_seconds": "number",
        "id_query_param": "str",
        "download_params": ("map", "str"),
        "url_id_markers": ("list", "str"),
        "folder_entry_pattern": "str",
        "html_content_type": "str",
        "fallback_user_agent": "str",
    },
    "connectors/fankit": {
        "pack_list_path": "str",
        "page_size": "int",
        "transport_attempts": "int",
        "timeout_seconds": "number",
        "backoff_start_seconds": "number",
        "backoff_cap_seconds": "number",
        "index_param": "str",
        "size_param": "str",
        "success_code": "int",
        "response_fields": ("map", "str"),
        "html_content_type": "str",
    },
    "connectors/pacchi": {
        "poll_enabled": "bool",
        "pacchi_backoff_seconds": ("list", "number"),
        "direct_attempts": "int",
        "direct_retry_seconds": "number",
        "page_fetch_attempts": "int",
        "page_transport_backoff_seconds": "number",
        "page_empty_backoff_seconds": "number",
        "window_fetch_attempts": "int",
        "window_transport_backoff_seconds": "number",
        "window_empty_backoff_seconds": "number",
        "empty_page_attempts": "int",
        "empty_page_backoff_seconds": "number",
        "base_env": "str",
        "post_base_env": "str",
        "account_env_template": "str",
        "post_base_fallback": "str",
        "direct_scan_chars": "int",
    },
    "sources/news": {
        "switches": {
            "dump": "bool",
            "extract": "bool",
            "generate": "bool",
            "upload": "bool",
        },
        "detail_pause_seconds": "number",
        "incremental_pages": "int",
        "list_page_size": "int",
        "banner_utc_offset": "str",
        "plan_record": "str",
        "summary_keys": ("list", "str"),
        "link_summary_keys": ("map", "str"),
        "type_names": ("map", "str"),
        "page_title_template": "str",
        "image_file_template": "str",
        "time_template": "str",
        "intro_template": "str",
        "duration_template": "str",
        "drops_template": "str",
        "series_top_template": "str",
        "series_history_template": "str",
        "jp_utc_offset_hours": "number",
        "tw_utc_offset_hours": "number",
        "jp_kinds": ("map", "str"),
        "block_tags": ("list", "str"),
        "months": ("map", "int"),
        "datetime_pattern": "str",
        "intro_pattern": "str",
        "five_pattern": "str",
        "four_pattern": "str",
        "mention_pattern": "str",
        "period_pattern": "str",
    },
    "sources/posts": {
        "switches": {
            "tracker": "bool",
            "search": "bool",
            "timeline": "bool",
            "wiki_writes": "bool",
        },
        "search_pages": "int",
        "timeline_pages": "int",
        "page_spacing_seconds": "number",
        "frame_offset_seconds": "number",
        "smp_move_pause_seconds": "number",
        "match": {
            "window_hours": "int",
            "high_distance": "int",
            "medium_distance": "int",
            "rescue_distance": "int",
            "shifted_distance": "int",
            "margin": "int",
            "rescue_margin": "int",
            "identical_distance": "int",
            "signature_size": "int",
            "maximum_shift": "int",
            "reported_candidates": "int",
            "odyssey_high_margin": "int",
        },
        "odyssey_direct_attempts": "int",
        "odyssey_attachment_scan_chars": "int",
        "odyssey_categories": ("list", "str"),
        "series_categories": ("map", ("list", "str")),
        "filename_prefixes": ("map", "str"),
        "smp_sections": ("map", "str"),
        "series_pages": ("map", "str"),
        "language_categories": ("map", "str"),
        "languages": ("list", "str"),
        "counterpart_languages": ("list", "str"),
        "odyssey_queries": ("map", "str"),
        "section_series": ("map", ("union", ("str", "none"))),
        "smp_page": "str",
        "smp_search_pages": "int",
        "smp_timeline_pages": "int",
        "smp_window_pages": "int",
        "smp_extra_queries": ("list", ("list", "str")),
        "evidence_prefixes": ("list", ("list", "str")),
        "video_extensions": ("list", "str"),
        "prefix_variants": ("map", ("list", "str")),
        "smp_series_order": ("list", "str"),
        "summary_keys": ("map", "str"),
        "smp_required_summary_keys": ("list", "str"),
        "odyssey_required_summary_keys": ("list", "str"),
        "cn_required_summary_keys": ("list", "str"),
        "odyssey_max_pages": "int",
        "cn_write_pause_seconds": "number",
        "grok_source_keys": ("list", "str"),
        "grok_post_url_template": "str",
        "grok_pool_name_template": "str",
        "grok_unrelated_env": ("list", "str"),
        "odyssey_page": "str",
        "odyssey_languages": ("list", "str"),
        "odyssey_account_languages": ("map", "str"),
        "odyssey_summaries": ("map", "str"),
        "smp_search_record": "str",
        "cn_default_record": "str",
        "cn_match_record": "str",
        "cn_plan_record": "str",
        "cn_state_record": "str",
        "smp_log_path": "str",
        "odyssey_log_path": "str",
        "cn_log_path": "str",
        "tracker_log_path": "str",
        "smp_series_names": ("list", "str"),
        "smp_credit_pattern": "str",
        "odyssey_episode_patterns": ("map", "str"),
        "odyssey_credit_pattern": "str",
        "cn_header_pattern": "str",
    },
    "sources/videos": {
        "languages": ("list", "str"),
        "upload_languages": ("list", "str"),
        "window_days": "int",
        "missing_after_days": "int",
        "jp_lump_days": ("map", "int"),
        "labels": ("map", "str"),
        "headings": ("map", ("union", ("str", "none"))),
        "trekker_kinds": ("list", "str"),
        "summary_keys": ("list", "str"),
        "page_summary_keys": ("map", "str"),
        "pilot_pages": ("list", "str"),
        "watch_url_template": "str",
        "aliases_file": "str",
        "overrides_file": "str",
        "uploads_record": "str",
        "state_record": "str",
        "plan_record": "str",
        "header_lines": "int",
        "title_decoration": "str",
        "bv_pattern": "str",
        "anchor_patterns": ("list", ("list", "str")),
        "cn_patterns": ("list", ("list", "str")),
        "upload_patterns": ("map", ("list", ("list", "str"))),
    },
    "sources/stickers": {
        "switches": {
            "fetch": "bool",
            "match": "bool",
            "upload": "bool",
            "audit_apply": "bool",
        },
        "hash_size": "int",
        "hash_max_distance": "int",
        "match_max_distance": "int",
        "match_margin": "int",
        "silhouette_height": "int",
        "silhouette_scale_min": "number",
        "silhouette_scale_max": "number",
        "silhouette_scale_step": "number",
        "silhouette_min_score": "number",
        "silhouette_margin": "number",
        "pack_signature_size": "int",
        "image_limit": "int",
        "timeout_seconds": "number",
        "language_categories": ("map", "str"),
        "category": "str",
        "audit_prefix": "str",
        "pack_category": "str",
        "counterpart_languages": ("list", "str"),
        "sheet_columns": "int",
        "sheet_wide_columns": "int",
        "sheet_cell_pixels": "int",
        "reference_language": "str",
        "named_counterpart_language": "str",
        "image_suffixes": ("list", "str"),
        "archive_fallback_suffix": "str",
        "raw_archive_dir": "str",
        "raw_archive_name": "str",
        "pack_files_dir": "str",
        "pack_dir_name": "str",
        "sheet_dir": "str",
        "sheet_name": "str",
        "manifest_dir": "str",
        "manifest_glob": "str",
        "character_table_file": "str",
        "character_data_repo_url": "str",
        "character_data_paths": ("map", "str"),
        "character_key_pattern": "str",
        "character_name_separator": "str",
        "title_template": "str",
        "title_id_template": "str",
        "sticker_template": "str",
        "sticker_parent_template": "str",
        "character_category_template": "str",
        "category_page_text_template": "str",
        "upload_summary_key": "str",
        "category_create_summary_key": "str",
        "sheet_label_pixels": "int",
        "sheet_image_inset_pixels": "int",
        "sheet_label_inset_pixels": "int",
        "sheet_label_max_chars": "int",
        "sheet_background": "str",
        "sheet_label_color": "str",
        "silhouette_alpha_threshold": "number",
        "silhouette_canvas_padding_pixels": "int",
        "legacy_name_pattern": "str",
        "legacy_name_id_pattern": "str",
        "legacy_name_meowber_pattern": "str",
        "legacy_name_daily_safety_pattern": "str",
        "legacy_name_daily_safety_pack_pattern": "str",
        "legacy_special_edition_name": "str",
        "legacy_jp_names": ("map", "str"),
        "legacy_kr_names": ("map", "str"),
        "legacy_unpacked_env": "str",
        "legacy_unpacked_dir": "str",
        "legacy_upload_required_summary_keys": ("list", "str"),
        "audit_summary_for_kind": ("map", "str"),
        "audit_move_summary_key": "str",
        "audit_required_summary_keys": ("list", "str"),
    },
}

# The standard keys every generated connector flags file starts with
GENERIC_CONNECTOR_SPEC = {
    "switches": {"poll": "bool"},
    "spacing_seconds": "number",
    "transport_attempts": "int",
    "timeout_seconds": "number",
}


def _type_name(value):
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "none"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "mapping"
    return type(value).__name__


def _scalar_matches(value, name):
    if name == "bool":
        return isinstance(value, bool)
    if name == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(
            value, bool
        )
    if name == "str":
        return isinstance(value, str)
    if name == "none":
        return value is None
    raise ValueError(f"unknown flags spec type: {name}")


def _describe(spec):
    if isinstance(spec, dict):
        return "a mapping"
    if isinstance(spec, tuple):
        if spec[0] == "list":
            return "a list"
        if spec[0] == "map":
            return "a mapping"
        return " or ".join(_describe(option) for option in spec[1])
    return {
        "bool": "a boolean",
        "int": "an integer",
        "number": "a number",
        "str": "a string",
        "none": "null",
    }[spec]


def _join(where, key):
    return f"{where}.{key}" if where else str(key)


def _check(label, where, value, spec, errors):
    """Check one value against its spec, appending named errors."""
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            errors.append(
                f"{label}: {where or 'top level'} must be a mapping, "
                f"got {_type_name(value)}"
            )
            return
        for key in value:
            if key not in spec:
                errors.append(
                    f"{label}: {_join(where, key)} is not an accepted key"
                )
        for key, subspec in spec.items():
            if key not in value:
                errors.append(f"{label}: {_join(where, key)} is required")
            else:
                _check(label, _join(where, key), value[key], subspec, errors)
        return
    if isinstance(spec, tuple):
        kind, inner = spec
        if kind == "list":
            if not isinstance(value, list):
                errors.append(
                    f"{label}: {where} must be a list, "
                    f"got {_type_name(value)}"
                )
                return
            for index, item in enumerate(value):
                _check(label, f"{where}[{index}]", item, inner, errors)
            return
        if kind == "map":
            if not isinstance(value, dict):
                errors.append(
                    f"{label}: {where} must be a mapping, "
                    f"got {_type_name(value)}"
                )
                return
            for key, item in value.items():
                if not isinstance(key, str):
                    errors.append(f"{label}: {where} keys must be strings")
                    continue
                _check(label, _join(where, key), item, inner, errors)
            return
        # A union matches when any of its options matches
        for option in inner:
            trial = []
            _check(label, where, value, option, trial)
            if not trial:
                return
        errors.append(
            f"{label}: {where} must be {_describe(spec)}, "
            f"got {_type_name(value)}"
        )
        return
    if not _scalar_matches(value, spec):
        errors.append(
            f"{label}: {where} must be {_describe(spec)}, "
            f"got {_type_name(value)}"
        )


def _spec_for(area, root):
    """Return the spec for one area, or None when no schema covers it."""
    if area in SCHEMAS:
        return SCHEMAS[area]
    if area.startswith("connectors/"):
        kind = area.split("/", 1)[1]
        if (root / "connectors" / f"{kind}.py").is_file():
            return GENERIC_CONNECTOR_SPEC
    return None


def validate_area(area, data, root=ROOT):
    """Return schema errors for one flags area's parsed contents."""
    label = f"flags/{area}.yaml"
    spec = _spec_for(area, root)
    if spec is None:
        return [f"{label}: no flags schema covers this area"]
    if not isinstance(data, dict):
        return [f"{label}: top level must be a mapping"]
    errors = []
    _check(label, "", data, spec, errors)
    return errors


def validate_flags(root=ROOT):
    """Return schema errors for every flags file under root.

    Every shipped file must validate against its area's spec, and
    every area with an exact spec must ship its file.
    """
    root = Path(root)
    flags_dir = root / "flags"
    errors = []
    found = {}
    if flags_dir.is_dir():
        for path in sorted(flags_dir.rglob("*.yaml")):
            area = path.relative_to(flags_dir).with_suffix("").as_posix()
            found[area] = path
    for area in SCHEMAS:
        if area not in found:
            errors.append(f"flags/{area}.yaml: flags file is missing")
    for area, path in found.items():
        with path.open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        errors.extend(validate_area(area, data, root))
    return errors
