-- 第九批公告明细。四种原表口径独立保存，不与天津清单 selected_item 建推断关系。
-- price 保存 CSV 原文；price_cents 用于精确的金额比较。

CREATE TABLE IF NOT EXISTS national_price (
    national_price_id INTEGER PRIMARY KEY,
    batch_no TEXT NOT NULL,
    group_no INTEGER NOT NULL CHECK (group_no > 0),
    product_name TEXT NOT NULL,
    form TEXT NOT NULL,
    specification_or_pack TEXT NOT NULL,
    unit TEXT NOT NULL,
    enterprise TEXT NOT NULL,
    price TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    provinces TEXT NOT NULL,
    source TEXT NOT NULL,
    locator TEXT NOT NULL,
    data_kind TEXT NOT NULL DEFAULT '真实' CHECK (data_kind = '真实'),
    UNIQUE (source, locator)
);

CREATE INDEX IF NOT EXISTS idx_national_price_group ON national_price (batch_no, group_no);

CREATE TABLE IF NOT EXISTS regional_price (
    regional_price_id INTEGER PRIMARY KEY,
    batch_no TEXT NOT NULL,
    region TEXT NOT NULL,
    product_name TEXT NOT NULL,
    form TEXT NOT NULL,
    specification_or_pack TEXT NOT NULL,
    pack_qty TEXT,
    unit TEXT,
    manufacturer TEXT NOT NULL,
    applicant TEXT,
    price TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    role TEXT NOT NULL,
    source TEXT NOT NULL,
    locator TEXT NOT NULL,
    price_basis TEXT NOT NULL,
    packaging_description TEXT,
    medical_code TEXT,
    note TEXT,
    data_kind TEXT NOT NULL DEFAULT '真实' CHECK (data_kind = '真实'),
    UNIQUE (source, locator)
);

CREATE INDEX IF NOT EXISTS idx_regional_price_region_role ON regional_price (batch_no, region, role);

CREATE TABLE IF NOT EXISTS province_award (
    province_award_id INTEGER PRIMARY KEY,
    batch_no TEXT NOT NULL,
    province TEXT NOT NULL,
    role TEXT NOT NULL,
    local_seq INTEGER NOT NULL CHECK (local_seq > 0),
    product_name TEXT NOT NULL,
    dosage_form TEXT NOT NULL,
    specification_or_pack TEXT NOT NULL,
    unit TEXT NOT NULL,
    enterprise TEXT NOT NULL,
    price TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    source TEXT NOT NULL,
    locator TEXT NOT NULL,
    check_status TEXT NOT NULL,
    data_kind TEXT NOT NULL DEFAULT '真实' CHECK (data_kind = '真实'),
    UNIQUE (source, locator)
);

CREATE INDEX IF NOT EXISTS idx_province_award_province_role ON province_award (batch_no, province, role);

CREATE TABLE IF NOT EXISTS national_supply_pack (
    national_supply_pack_id INTEGER PRIMARY KEY,
    batch_no TEXT NOT NULL,
    group_no INTEGER NOT NULL CHECK (group_no > 0),
    product_name TEXT NOT NULL,
    dosage_form TEXT NOT NULL,
    specification_or_pack TEXT NOT NULL,
    packaging_description TEXT NOT NULL,
    unit TEXT NOT NULL,
    enterprise TEXT NOT NULL,
    price TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    source TEXT NOT NULL,
    locator TEXT NOT NULL,
    data_kind TEXT NOT NULL DEFAULT '真实' CHECK (data_kind = '真实'),
    UNIQUE (source, locator)
);

CREATE INDEX IF NOT EXISTS idx_national_supply_pack_group ON national_supply_pack (batch_no, group_no);
