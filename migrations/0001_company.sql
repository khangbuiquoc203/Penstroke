-- Companies and their employees.

-- Puts a wall on a table. A row is visible, and can be written, only while its company is set for
-- the current transaction. A private table also needs its person. Unset means no rows at all.
-- The settings become empty text after a transaction, so NULLIF turns that into "unset".
CREATE PROCEDURE build_wall(target regclass, private boolean)
LANGUAGE plpgsql
AS $$
DECLARE
    rule text := 'company_id = NULLIF(current_setting(''penstroke.company_id'', true), '''')::uuid';
BEGIN
    IF private THEN
        rule := rule
            || ' AND person_no = NULLIF(current_setting(''penstroke.person_no'', true), '''')::integer';
    END IF;
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY', target);
    EXECUTE format('CREATE POLICY wall ON %s USING (%s)', target, rule);
END
$$;
REVOKE EXECUTE ON PROCEDURE build_wall FROM PUBLIC;

CREATE TABLE company (
    company_id uuid PRIMARY KEY, -- calculated from slug, so slug never changes
    slug text NOT NULL CHECK (slug ~ '^[a-z][a-z0-9-]{0,62}$'),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
    time_zone text NOT NULL,
    work_week smallint[] NOT NULL -- 1 is Monday, 7 is Sunday
        CHECK (cardinality(work_week) > 0 AND work_week <@ '{1,2,3,4,5,6,7}'),
    daily_questions integer NOT NULL CHECK (daily_questions > 0),
    daily_questions_per_person integer NOT NULL CHECK (daily_questions_per_person > 0),
    daily_proposals_per_person integer NOT NULL CHECK (daily_proposals_per_person > 0),
    model_policy text NOT NULL CHECK (model_policy ~ '^[a-z][a-z0-9_-]{0,39}$')
);
CALL build_wall('company', private => false);
GRANT SELECT ON company TO
    penstroke_front_door, penstroke_agent_worker, penstroke_tools_server, penstroke_action_service,
    penstroke_ingestion;
GRANT SELECT, INSERT, UPDATE ON company TO penstroke_operator;

CREATE TABLE company_holiday (
    company_id uuid NOT NULL REFERENCES company,
    date date NOT NULL,
    PRIMARY KEY (company_id, date)
);
CALL build_wall('company_holiday', private => false);
GRANT SELECT ON company_holiday TO
    penstroke_front_door, penstroke_agent_worker, penstroke_tools_server, penstroke_action_service,
    penstroke_ingestion;
GRANT SELECT, INSERT, UPDATE, DELETE ON company_holiday TO penstroke_operator;

CREATE TABLE leave_type (
    company_id uuid NOT NULL REFERENCES company,
    code text NOT NULL CHECK (code ~ '^[a-z][a-z0-9_]{0,39}$'),
    label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 100),
    PRIMARY KEY (company_id, code)
);
CALL build_wall('leave_type', private => false);
GRANT SELECT ON leave_type TO
    penstroke_front_door, penstroke_agent_worker, penstroke_tools_server, penstroke_action_service,
    penstroke_ingestion;
GRANT SELECT, INSERT, UPDATE, DELETE ON leave_type TO penstroke_operator;

CREATE TABLE employee (
    company_id uuid NOT NULL REFERENCES company,
    person_no integer NOT NULL CHECK (person_no > 0),
    sign_in_id text NOT NULL CHECK (char_length(sign_in_id) BETWEEN 1 AND 255),
    display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 200),
    active_from date NOT NULL,
    active_until date CHECK (active_until >= active_from), -- the last active day
    PRIMARY KEY (company_id, person_no),
    UNIQUE (company_id, sign_in_id)
);
CALL build_wall('employee', private => true);
GRANT SELECT ON employee TO penstroke_tools_server, penstroke_action_service;
GRANT SELECT, INSERT, UPDATE ON employee TO penstroke_operator;

CREATE TABLE leave_allowance (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    leave_type text NOT NULL,
    year integer NOT NULL CHECK (year BETWEEN 2000 AND 2999),
    days integer NOT NULL CHECK (days >= 0),
    PRIMARY KEY (company_id, person_no, leave_type, year),
    FOREIGN KEY (company_id, person_no) REFERENCES employee,
    FOREIGN KEY (company_id, leave_type) REFERENCES leave_type
);
CALL build_wall('leave_allowance', private => true);
GRANT SELECT ON leave_allowance TO penstroke_tools_server, penstroke_action_service;
GRANT SELECT, INSERT, UPDATE ON leave_allowance TO penstroke_operator;
