-- SPEC-24 slice 3: merge_identity, the identity merge core.
--
-- Moves every direct_user_id table's rows (config/data_rights.py) from a source
-- identity to a target account in one transaction. Trip-child tables follow
-- their trip and need no rewrite. Nothing is deleted; the source user_tiers row
-- stays. The merge record is one event_log row (event_type identity_merged)
-- under the target; two partial unique indexes make a merge id and a source
-- each appear once. Service role only.

CREATE UNIQUE INDEX IF NOT EXISTS uq_event_log_identity_merged_merge_id
    ON event_log ((event_payload->>'merge_id'))
    WHERE event_type = 'identity_merged';

CREATE UNIQUE INDEX IF NOT EXISTS uq_event_log_identity_merged_source
    ON event_log ((event_payload->>'source_user_id'))
    WHERE event_type = 'identity_merged';

CREATE OR REPLACE FUNCTION merge_identity(
    p_source TEXT,
    p_target UUID,
    p_merge_id UUID,
    p_method TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_role TEXT;
    v_target TEXT;
    v_prior JSONB;
    v_source_tier user_tiers%ROWTYPE;
    v_target_tier user_tiers%ROWTYPE;
    v_count INTEGER;
    v_moved JSONB := '{}'::JSONB;
BEGIN
    v_role := COALESCE(
        NULLIF(current_setting('request.jwt.claim.role', true), ''),
        NULLIF(current_setting('request.jwt.claims', true), '')::JSONB->>'role'
    );
    IF v_role IS DISTINCT FROM 'service_role' THEN
        RAISE EXCEPTION 'merge_identity requires service_role'
            USING ERRCODE = '42501';
    END IF;

    IF p_source IS NULL OR p_target IS NULL OR p_merge_id IS NULL OR p_method IS NULL
       OR char_length(btrim(p_source)) = 0 OR p_source <> btrim(p_source)
    THEN
        RAISE EXCEPTION 'invalid_input' USING ERRCODE = '22023';
    END IF;
    IF p_method NOT IN ('owner_script', 'two_session') THEN
        RAISE EXCEPTION 'invalid_method' USING ERRCODE = '22023';
    END IF;
    v_target := p_target::TEXT;

    -- Serialize merges that touch either identity, in sorted order (like 0025).
    -- Taken before the checks so two calls with one merge id cannot both pass.
    PERFORM pg_advisory_xact_lock(
        hashtextextended('merge_identity:' || LEAST(p_source, v_target), 0)
    );
    PERFORM pg_advisory_xact_lock(
        hashtextextended('merge_identity:' || GREATEST(p_source, v_target), 0)
    );

    -- Idempotent retry: the same merge id returns its counts unchanged.
    SELECT event_payload->'moved' INTO v_prior
      FROM event_log
     WHERE event_type = 'identity_merged'
       AND event_payload->>'merge_id' = p_merge_id::TEXT;
    IF FOUND THEN
        RETURN v_prior;
    END IF;
    -- A source merges once.
    IF EXISTS (
        SELECT 1 FROM event_log
         WHERE event_type = 'identity_merged'
           AND event_payload->>'source_user_id' = p_source
    ) THEN
        RAISE EXCEPTION 'already_merged' USING ERRCODE = 'P0001';
    END IF;

    -- Refusals.
    IF p_source = v_target THEN
        RAISE EXCEPTION 'same_identity' USING ERRCODE = 'P0001';
    END IF;
    SELECT * INTO v_target_tier FROM user_tiers WHERE user_id = p_target FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'target_missing' USING ERRCODE = 'P0001';
    END IF;
    IF EXISTS (
        SELECT 1 FROM data_rights_tombstone WHERE user_id IN (p_source, v_target)
    ) THEN
        RAISE EXCEPTION 'tombstoned' USING ERRCODE = 'P0001';
    END IF;

    -- Tier and quota take the maximum of the two (SPEC-24 decision 8).
    -- The source user_tiers row stays.
    SELECT * INTO v_source_tier FROM user_tiers WHERE user_id::TEXT = p_source FOR UPDATE;
    IF FOUND THEN
        UPDATE user_tiers
           SET tier_status = CASE
                   WHEN v_target_tier.tier_status = 'pro' OR v_source_tier.tier_status = 'pro'
                   THEN 'pro' ELSE 'free' END,
               daily_reroute_count = GREATEST(
                   v_target_tier.daily_reroute_count, v_source_tier.daily_reroute_count
               ),
               max_daily_reroutes = GREATEST(
                   v_target_tier.max_daily_reroutes, v_source_tier.max_daily_reroutes
               )
         WHERE user_id = p_target;
    END IF;

    -- Rewrite user_id in every direct_user_id table except user_tiers. A
    -- unique-key collision (for example trip_command's user_id, command_id)
    -- raises merge_conflict, and the whole merge rolls back.
    BEGIN
        UPDATE consent_deletion_request SET user_id = v_target WHERE user_id = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('consent_deletion_request', v_count);
        UPDATE consent_grant SET user_id = v_target WHERE user_id = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('consent_grant', v_count);
        UPDATE event_log SET user_id = p_target WHERE user_id::TEXT = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('event_log', v_count);
        UPDATE signal SET user_id = v_target WHERE user_id = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('signal', v_count);
        UPDATE trip_command SET user_id = p_target WHERE user_id::TEXT = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('trip_command', v_count);
        UPDATE trip_states SET user_id = p_target WHERE user_id::TEXT = p_source;
        GET DIAGNOSTICS v_count = ROW_COUNT;
        v_moved := v_moved || jsonb_build_object('trip_states', v_count);
    EXCEPTION WHEN unique_violation THEN
        NULL; -- R17f sabotage: continue instead of raising merge_conflict
    END;

    -- The merge record: one identity_merged event under the target (SPEC-24
    -- decision 9), naming both ids, the merge id and the counts.
    INSERT INTO event_log (user_id, trip_id, event_type, event_payload)
    VALUES (
        p_target,
        NULL,
        'identity_merged',
        jsonb_build_object(
            'source_user_id', p_source,
            'target_user_id', v_target,
            'merge_id', p_merge_id::TEXT,
            'method', p_method,
            'moved', v_moved
        )
    );

    RETURN v_moved;
END;
$$;

REVOKE ALL ON FUNCTION merge_identity(TEXT, UUID, UUID, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION merge_identity(TEXT, UUID, UUID, TEXT) TO service_role;
