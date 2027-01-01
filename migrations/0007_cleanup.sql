-- The account that deletes old data, forgets a person and removes a company. No running part has
-- it. It can delete rows, and read only the identifiers and dates that choose them.
--
-- Rows of a person who was forgotten can no longer be found by person. So for this account alone,
-- private rows match on company only. It still sees one company at a time.
CREATE PROCEDURE open_for_cleanup(target regclass, private boolean, readable text)
LANGUAGE plpgsql
AS $$
DECLARE
    rule text := 'company_id = NULLIF(current_setting(''penstroke.company_id'', true), '''')::uuid';
BEGIN
    EXECUTE format('GRANT DELETE, SELECT (%s) ON %s TO penstroke_cleanup', readable, target);
    IF private THEN
        EXECUTE format(
            'CREATE POLICY cleanup_read ON %s FOR SELECT TO penstroke_cleanup USING (%s)',
            target, rule);
        EXECUTE format(
            'CREATE POLICY cleanup_delete ON %s FOR DELETE TO penstroke_cleanup USING (%s)',
            target, rule);
    END IF;
END
$$;
REVOKE EXECUTE ON PROCEDURE open_for_cleanup FROM PUBLIC;

CALL open_for_cleanup('company', false, 'company_id');
CALL open_for_cleanup('company_holiday', false, 'company_id');
CALL open_for_cleanup('leave_type', false, 'company_id');
CALL open_for_cleanup('employee', true, 'company_id, person_no');
CALL open_for_cleanup('leave_allowance', true, 'company_id, person_no');

CALL open_for_cleanup('handbook_version', false, 'company_id, version_id, published_at');
CALL open_for_cleanup('passage', false, 'company_id, version_id');

CALL open_for_cleanup('conversation', true, 'company_id, person_no, conversation_id, created_at');
CALL open_for_cleanup(
    'message', true, 'company_id, person_no, message_id, conversation_id, created_at');
CALL open_for_cleanup('turn', true, 'company_id, person_no, turn_id, message_id, created_at');
CALL open_for_cleanup('turn_pin', true, 'company_id, person_no, turn_id');
CALL open_for_cleanup('turn_result', true, 'company_id, person_no, turn_id');
CALL open_for_cleanup('company_usage', false, 'company_id, day');

CALL open_for_cleanup('proposal', true, 'company_id, person_no, proposal_id, created_at');
CALL open_for_cleanup(
    'decision', true, 'company_id, person_no, decision_id, proposal_id, decided_at');
CALL open_for_cleanup('action', true, 'company_id, person_no, acted_at');
CALL open_for_cleanup('audit_entry', true, 'company_id, person_no, acted_at');

-- The queues have no wall. The credential of a waiting question stays unreadable.
CALL open_for_cleanup('turn_queue', false, 'company_id, turn_id');
CALL open_for_cleanup('action_queue', false, 'company_id, person_no, decision_id');
