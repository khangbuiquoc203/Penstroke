-- Published handbooks. A version and its passages are added in one transaction and never changed.

CREATE TABLE handbook_version (
    company_id uuid NOT NULL REFERENCES company,
    version_id uuid NOT NULL,
    source text NOT NULL,
    source_commit text NOT NULL,
    embedding_model text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(), -- the latest one is current
    PRIMARY KEY (company_id, version_id)
);
CREATE INDEX ON handbook_version (company_id, published_at DESC);
CALL build_wall('handbook_version', private => false);
GRANT SELECT ON handbook_version TO penstroke_tools_server, penstroke_ingestion;
GRANT INSERT (company_id, version_id, source, source_commit, embedding_model)
    ON handbook_version TO penstroke_ingestion;

-- There is no approximate index on `embedding`. One index would be shared by all companies, and
-- filtering by company after such a search can lose results. A search reads one version in full.
CREATE TABLE passage (
    company_id uuid NOT NULL,
    passage_id uuid NOT NULL,
    version_id uuid NOT NULL,
    page_path text NOT NULL,
    page_title text NOT NULL,
    heading text NOT NULL,
    position integer NOT NULL CHECK (position >= 0),
    body text NOT NULL CHECK (body <> ''),
    search_text tsvector NOT NULL GENERATED ALWAYS AS (
        setweight(to_tsvector('english', page_title || ' ' || heading), 'A')
        || to_tsvector('english', body)
    ) STORED,
    embedding halfvec(384) NOT NULL,
    PRIMARY KEY (company_id, passage_id),
    UNIQUE (company_id, version_id, page_path, position),
    FOREIGN KEY (company_id, version_id) REFERENCES handbook_version
);
CALL build_wall('passage', private => false);
GRANT SELECT ON passage TO penstroke_tools_server;
GRANT INSERT (
    company_id, passage_id, version_id, page_path, page_title, heading, position, body, embedding
) ON passage TO penstroke_ingestion;
