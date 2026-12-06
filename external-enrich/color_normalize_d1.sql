-- D1 color normalization catch-up — run AFTER sync_wave7_d1.py during the post-00:00 UTC sequence.
-- Turso + Supabase were normalized 2026-12-06 17:2x UTC (273 rows); D1 was blocked by the 7500 quota.
-- ابرش (150 rows) is deliberately EXCLUDED pending the user's Grey-vs-Roan decision.
-- Single atomic statement; then facet recompute with D1-native generated_at.

UPDATE horses SET color_desc = CASE color_desc
  WHEN 'کهر' THEN 'Bay'
  WHEN 'قره کهر' THEN 'dk/ Bay'
  WHEN 'کرنگ' THEN 'Chestnut'
  WHEN 'کرنگ سیر' THEN 'dk/Ch'
  WHEN 'مشکی' THEN 'Black'
  WHEN 'سفید' THEN 'Grey'
  WHEN 'نیله' THEN 'Grey'
  WHEN 'نیله ابرش' THEN 'Grey'
  WHEN 'سمند' THEN 'Dun'
END
WHERE color_desc IN ('کهر','قره کهر','کرنگ','کرنگ سیر','مشکی','سفید','نیله','نیله ابرش','سمند');

-- Recompute the 13 color facets (deleted_at IS NULL AND is_active = 1) in one statement each.
-- Run via d1_exec-style caller (multi-statement OK for D1).
UPDATE registry_filter_counts SET count_value = (SELECT COUNT(*) FROM horses WHERE deleted_at IS NULL AND is_active = 1 AND color_desc = registry_filter_counts.filter_value), generated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE filter_key = 'color';
