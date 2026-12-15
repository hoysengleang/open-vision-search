-- One text vector per product and model: the embedding of "a photo of <title>".
-- Search adds its similarity to the photo as a small bonus on top of the visual
-- score. text_hash lets sync skip products whose text did not change.

CREATE TABLE product_text_vectors (
    tenant_id      TEXT NOT NULL REFERENCES tenants (id) ON DELETE CASCADE,
    product_id     TEXT NOT NULL,
    model_version  TEXT NOT NULL,
    dimension      INTEGER NOT NULL,
    vector         BLOB NOT NULL,
    text_hash      TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    PRIMARY KEY (tenant_id, product_id, model_version),
    FOREIGN KEY (tenant_id, product_id)
        REFERENCES products (tenant_id, id) ON DELETE CASCADE
);
