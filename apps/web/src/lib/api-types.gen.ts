/**
 * Generated from contracts/openapi.json by tools/gen-api-types.mjs.
 * Do not edit by hand: run scripts\contract.ps1 after changing the API.
 */

export interface paths {
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Login */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Logout
         * @description Revoke server-side; the cookie alone is not what ends the session.
         */
        post: operations["logout_api_v1_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout-all": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Logout All
         * @description Revoke every session of the current user.
         */
        post: operations["logout_all_api_v1_auth_logout_all_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Me */
        get: operations["me_api_v1_auth_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Change Password
         * @description Change the signed-in user's own password. Needs the current password;
         *     on success every session of the user ends, this one included.
         */
        post: operations["change_password_api_v1_auth_password_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/goal-rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Goal Rules */
        get: operations["get_goal_rules_api_v1_goal_rules_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invitations/accept": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Accept Invitation
         * @description Accept as the signed-in user. The invitation must be for this account's
         *     e-mail address; the account's password is not involved and not changed.
         */
        post: operations["accept_invitation_api_v1_invitations_accept_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invitations/lookup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Lookup Invitation
         * @description What an invitation offers. The token travels in the body, never in the
         *     address. Needs no session: the token is the credential.
         */
        post: operations["lookup_invitation_api_v1_invitations_lookup_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invitations/register": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Register From Invitation
         * @description Create the invited person's account with a password of their own
         *     choosing. Only possible while no account has that e-mail address: an
         *     existing account signs in and accepts, so this can never reset a password.
         *     The new user signs in afterwards; no session is created here.
         */
        post: operations["register_from_invitation_api_v1_invitations_register_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/client-link/inspect": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Inspect Link
         * @description What the client's page shows before anything happens. An unknown link
         *     learns nothing but ``invalid``.
         */
        post: operations["inspect_link_api_v1_meta_client_link_inspect_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/client-link/result": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Link Result */
        get: operations["link_result_api_v1_meta_client_link_result_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/client-link/start": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start From Link */
        post: operations["start_from_link_api_v1_meta_client_link_start_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/assets/{asset_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Asset */
        get: operations["get_asset_api_v1_orgs__org_id__assets__asset_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/assets/{asset_id}/content": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Download Asset
         * @description The original bytes, always as a download: never rendered or executed by
         *     the browser, never cached, never reachable without this authorization.
         */
        get: operations["download_asset_api_v1_orgs__org_id__assets__asset_id__content_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/audit-events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Audit Events */
        get: operations["list_audit_events_api_v1_orgs__org_id__audit_events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Brands */
        get: operations["list_brands_api_v1_orgs__org_id__brands_get"];
        put?: never;
        /** Create Brand */
        post: operations["create_brand_api_v1_orgs__org_id__brands_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Brand */
        get: operations["get_brand_api_v1_orgs__org_id__brands__brand_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Brand */
        patch: operations["update_brand_api_v1_orgs__org_id__brands__brand_id__patch"];
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/assets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Assets */
        get: operations["list_assets_api_v1_orgs__org_id__brands__brand_id__assets_get"];
        put?: never;
        /** Upload Asset */
        post: operations["upload_asset_api_v1_orgs__org_id__brands__brand_id__assets_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/conversation-events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Events */
        get: operations["list_events_api_v1_orgs__org_id__brands__brand_id__conversation_events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/conversation-events/synthetic": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create Synthetic Comment
         * @description Store one synthetic Instagram comment and queue its run. A repeated
         *     event (same event id, or same comment id) returns the first one: 200,
         *     ``duplicate: true``, and nothing new is queued or recorded.
         */
        post: operations["create_synthetic_comment_api_v1_orgs__org_id__brands__brand_id__conversation_events_synthetic_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/goals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Goals */
        get: operations["list_goals_api_v1_orgs__org_id__brands__brand_id__goals_get"];
        put?: never;
        /** Create Goal */
        post: operations["create_goal_api_v1_orgs__org_id__brands__brand_id__goals_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/goals/{goal_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Goal */
        get: operations["get_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Goal */
        patch: operations["update_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__patch"];
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/goals/{goal_id}/archive": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Archive Goal */
        post: operations["archive_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__archive_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Connection */
        get: operations["get_connection_api_v1_orgs__org_id__brands__brand_id__instagram_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/connect": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Connection
         * @description Create a single-use state and return the address to send the browser to.
         */
        post: operations["start_connection_api_v1_orgs__org_id__brands__brand_id__instagram_connect_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/disconnect": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Disconnect
         * @description Delete the stored token and everything that was read. Local only: Meta
         *     documents no call that revokes this kind of token, so the business that
         *     authorized the app removes it from its own connected apps (docs/instagram.md).
         */
        post: operations["disconnect_api_v1_orgs__org_id__brands__brand_id__instagram_disconnect_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get History */
        get: operations["get_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_get"];
        put?: never;
        /** Start History */
        post: operations["start_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/history/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Cancel History
         * @description Stop the active import. Stored media and the checkpoint are kept; the
         *     import can be resumed.
         */
        post: operations["cancel_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/invitations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Links */
        get: operations["list_links_api_v1_orgs__org_id__brands__brand_id__instagram_invitations_get"];
        put?: never;
        /** Create Link */
        post: operations["create_link_api_v1_orgs__org_id__brands__brand_id__instagram_invitations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/invitations/{invitation_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revoke Link */
        post: operations["revoke_link_api_v1_orgs__org_id__brands__brand_id__instagram_invitations__invitation_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/media": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Media */
        get: operations["list_media_api_v1_orgs__org_id__brands__brand_id__instagram_media_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/pending-replacement/{replacement_id}/approve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Approve Replacement */
        post: operations["approve_replacement_api_v1_orgs__org_id__brands__brand_id__instagram_pending_replacement__replacement_id__approve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/pending-replacement/{replacement_id}/reject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reject Replacement */
        post: operations["reject_replacement_api_v1_orgs__org_id__brands__brand_id__instagram_pending_replacement__replacement_id__reject_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/select-account": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Select Account
         * @description When the authorization covers several accounts: choose the brand's one.
         */
        post: operations["select_account_api_v1_orgs__org_id__brands__brand_id__instagram_select_account_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/brands/{brand_id}/instagram/sync": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Sync
         * @description Queue one read of the profile and recent media. A sync that is already
         *     waiting or running is returned instead of queuing another.
         */
        post: operations["start_sync_api_v1_orgs__org_id__brands__brand_id__instagram_sync_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/budget-reservations/{reservation_id}/resolve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Resolve Reservation
         * @description A person records what really happened to a reservation whose charge is
         *     unknown: the actual amount, or a confirmation that nothing was charged.
         */
        post: operations["resolve_reservation_api_v1_orgs__org_id__budget_reservations__reservation_id__resolve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/budgets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Budgets */
        get: operations["list_budgets_api_v1_orgs__org_id__budgets_get"];
        put?: never;
        /** Create Budget */
        post: operations["create_budget_api_v1_orgs__org_id__budgets_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/budgets/{budget_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Budget */
        patch: operations["update_budget_api_v1_orgs__org_id__budgets__budget_id__patch"];
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/budgets/{budget_id}/ledger": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Ledger */
        get: operations["list_ledger_api_v1_orgs__org_id__budgets__budget_id__ledger_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/budgets/{budget_id}/reservations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Reservations */
        get: operations["list_reservations_api_v1_orgs__org_id__budgets__budget_id__reservations_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/conversation-events/{event_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Trace
         * @description Diagnostic view of one event: the event, its job, and every record the
         *     run produced, each traceable to the post and the event.
         */
        get: operations["get_trace_api_v1_orgs__org_id__conversation_events__event_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/invitations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Invitations */
        get: operations["list_invitations_api_v1_orgs__org_id__invitations_get"];
        put?: never;
        /**
         * Create Invitation
         * @description Create a single-use, expiring invitation. Nothing is sent to anyone:
         *     the token in the answer is for the administrator to deliver by hand. An
         *     open invitation for the same address is replaced.
         */
        post: operations["create_invitation_api_v1_orgs__org_id__invitations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/invitations/{invitation_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revoke Invitation */
        post: operations["revoke_invitation_api_v1_orgs__org_id__invitations__invitation_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Jobs */
        get: operations["list_jobs_api_v1_orgs__org_id__jobs_get"];
        put?: never;
        /** Create Job */
        post: operations["create_job_api_v1_orgs__org_id__jobs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Job */
        get: operations["get_job_api_v1_orgs__org_id__jobs__job_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs/{job_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Cancel Job */
        post: operations["cancel_job_api_v1_orgs__org_id__jobs__job_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs/{job_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Job Events
         * @description Timeline of one job, for anyone who may read the job.
         */
        get: operations["job_events_api_v1_orgs__org_id__jobs__job_id__events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs/{job_id}/result": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Job Result */
        get: operations["get_job_result_api_v1_orgs__org_id__jobs__job_id__result_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/jobs/{job_id}/usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Job Usage */
        get: operations["job_usage_api_v1_orgs__org_id__jobs__job_id__usage_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/members": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Members */
        get: operations["list_members_api_v1_orgs__org_id__members_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/members/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Member */
        patch: operations["update_member_api_v1_orgs__org_id__members__user_id__patch"];
        trace?: never;
    };
    "/api/v1/orgs/{org_id}/usage-events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Usage Events */
        get: operations["list_usage_events_api_v1_orgs__org_id__usage_events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AssetList */
        AssetList: {
            /** Items */
            items: components["schemas"]["AssetOut"][];
        };
        /** AssetOut */
        AssetOut: {
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Media Type */
            media_type: string;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Original Filename */
            original_filename: string;
            /** Sha256 */
            sha256: string;
            /** Size Bytes */
            size_bytes: number;
        };
        /** AuditEventList */
        AuditEventList: {
            /** Items */
            items: components["schemas"]["AuditEventOut"][];
        };
        /** AuditEventOut */
        AuditEventOut: {
            /** Action */
            action: string;
            /** Actor Label */
            actor_label: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Data */
            data: {
                [key: string]: unknown;
            };
            /** Entity Id */
            entity_id: string | null;
            /** Entity Type */
            entity_type: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Job Id */
            job_id: string | null;
        };
        /** BrandCreate */
        BrandCreate: {
            /** Audience */
            audience?: string | null;
            /** Description */
            description?: string | null;
            /** Industry */
            industry?: string | null;
            /** Instagram Handle */
            instagram_handle?: string | null;
            /** Name */
            name: string;
            /** Primary Locale */
            primary_locale?: string | null;
            /** Slug */
            slug: string;
            /** Website Url */
            website_url?: string | null;
        };
        /** BrandList */
        BrandList: {
            /** Items */
            items: components["schemas"]["BrandOut"][];
        };
        /** BrandOut */
        BrandOut: {
            /** Audience */
            audience: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Created By */
            created_by: string | null;
            /** Description */
            description: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Industry */
            industry: string | null;
            /** Instagram Handle */
            instagram_handle: string | null;
            /** Name */
            name: string;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Primary Locale */
            primary_locale: string | null;
            /** Slug */
            slug: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
            /** Website Url */
            website_url: string | null;
        };
        /** BrandUpdate */
        BrandUpdate: {
            /** Audience */
            audience?: string | null;
            /** Description */
            description?: string | null;
            /** Industry */
            industry?: string | null;
            /** Instagram Handle */
            instagram_handle?: string | null;
            /** Name */
            name?: string | null;
            /** Primary Locale */
            primary_locale?: string | null;
            /** Version */
            version: number;
            /** Website Url */
            website_url?: string | null;
        };
        /** BudgetCreate */
        BudgetCreate: {
            /**
             * Category
             * @enum {string}
             */
            category: "ai_inference" | "research" | "media_processing" | "other";
            /** Currency */
            currency: string;
            /** Limit Amount */
            limit_amount: number | string;
            /**
             * Period Month
             * Format: date
             */
            period_month: string;
            /** Provider */
            provider?: string | null;
        };
        /** BudgetList */
        BudgetList: {
            /** Items */
            items: components["schemas"]["BudgetOut"][];
        };
        /** BudgetOut */
        BudgetOut: {
            /** Actual Settled */
            actual_settled: string;
            /** Available */
            available: string;
            /**
             * Category
             * @enum {string}
             */
            category: "ai_inference" | "research" | "media_processing" | "other";
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Currency */
            currency: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Limit Amount */
            limit_amount: string;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Over Limit */
            over_limit: boolean;
            /**
             * Period Month
             * Format: date
             */
            period_month: string;
            /** Provider */
            provider: string | null;
            /** Released Count */
            released_count: number;
            /** Released Estimate */
            released_estimate: string;
            /** Reserved Count */
            reserved_count: number;
            /** Reserved Estimate */
            reserved_estimate: string;
            /** Settled Count */
            settled_count: number;
            /**
             * Status
             * @enum {string}
             */
            status: "active" | "closed";
            /** Unresolved Count */
            unresolved_count: number;
            /** Unresolved Estimate */
            unresolved_estimate: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /** BudgetUpdate */
        BudgetUpdate: {
            /** Limit Amount */
            limit_amount?: number | string | null;
            /** Status */
            status?: ("active" | "closed") | null;
            /** Version */
            version: number;
        };
        /** ContactOut */
        ContactOut: {
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Event Count */
            event_count: number;
            /**
             * First Event Id
             * Format: uuid
             */
            first_event_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Last Event Id
             * Format: uuid
             */
            last_event_id: string;
            /**
             * Platform
             * @constant
             */
            platform: "instagram";
            /** Platform User Id */
            platform_user_id: string;
            /**
             * Source
             * @constant
             */
            source: "instagram_comment";
            /**
             * Stage
             * @constant
             */
            stage: "lead";
            /** Synthetic */
            synthetic: boolean;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Username */
            username: string;
        };
        /** ConversationEventList */
        ConversationEventList: {
            /** Items */
            items: components["schemas"]["ConversationEventOut"][];
        };
        /** ConversationEventOut */
        ConversationEventOut: {
            /** Author Id */
            author_id: string;
            /** Author Username */
            author_username: string;
            /** Body */
            body: string;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Comment Id */
            comment_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Denial Reason */
            denial_reason: string | null;
            /** Eligibility */
            eligibility: {
                [key: string]: unknown;
            };
            /** External Event Id */
            external_event_id: string;
            /** Flow Name */
            flow_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Job Id */
            job_id: string | null;
            /**
             * Kind
             * @constant
             */
            kind: "comment";
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Outcome */
            outcome: ("no_match" | "reply_intended" | "reply_denied" | "no_reply") | null;
            /**
             * Platform
             * @constant
             */
            platform: "instagram";
            /** Post Id */
            post_id: string;
            /** Processed At */
            processed_at: string | null;
            /**
             * Source
             * @constant
             */
            source: "synthetic";
        };
        /** ConversationEventSubmitted */
        ConversationEventSubmitted: {
            /** Author Id */
            author_id: string;
            /** Author Username */
            author_username: string;
            /** Body */
            body: string;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Comment Id */
            comment_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Denial Reason */
            denial_reason: string | null;
            /** Duplicate */
            duplicate: boolean;
            /** Eligibility */
            eligibility: {
                [key: string]: unknown;
            };
            /** External Event Id */
            external_event_id: string;
            /** Flow Name */
            flow_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Job Id */
            job_id: string | null;
            /**
             * Kind
             * @constant
             */
            kind: "comment";
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Outcome */
            outcome: ("no_match" | "reply_intended" | "reply_denied" | "no_reply") | null;
            /**
             * Platform
             * @constant
             */
            platform: "instagram";
            /** Post Id */
            post_id: string;
            /** Processed At */
            processed_at: string | null;
            /**
             * Source
             * @constant
             */
            source: "synthetic";
        };
        /** ConversationJobOut */
        ConversationJobOut: {
            /** Attempt */
            attempt: number;
            /** Error */
            error: {
                [key: string]: unknown;
            } | null;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter";
        };
        /** ConversationTrace */
        ConversationTrace: {
            /** Audit Events */
            audit_events: components["schemas"]["AuditEventOut"][];
            /** Contacts */
            contacts: components["schemas"]["ContactOut"][];
            event: components["schemas"]["ConversationEventOut"];
            /** Handoffs */
            handoffs: components["schemas"]["HandoffOut"][];
            job: components["schemas"]["ConversationJobOut"] | null;
            /** Notice */
            notice: string;
            /** Policy */
            policy: {
                [key: string]: unknown;
            } | null;
            /** Reply Intents */
            reply_intents: components["schemas"]["ReplyIntentOut"][];
            /**
             * Simulated
             * @constant
             */
            simulated: true;
            /** Steps */
            steps: {
                [key: string]: unknown;
            }[];
        };
        /** GoalCreate */
        GoalCreate: {
            /** Baseline Null Reason */
            baseline_null_reason?: ("not_measured_yet" | "not_available") | null;
            /** Baseline Value */
            baseline_value?: number | string | null;
            /** Currency */
            currency?: string | null;
            /**
             * Data Source
             * @enum {string}
             */
            data_source: "instagram_insights" | "meta_ads" | "web_analytics" | "crm" | "ecommerce" | "manual" | "other";
            /**
             * Direction
             * @default increase
             * @enum {string}
             */
            direction: "increase" | "decrease";
            /**
             * Due On
             * Format: date
             */
            due_on: string;
            /**
             * Goal Type
             * @enum {string}
             */
            goal_type: "awareness" | "engagement" | "audience_growth" | "traffic" | "leads" | "sales" | "retention" | "other";
            /**
             * Metric
             * @enum {string}
             */
            metric: "reach" | "impressions" | "followers" | "engagement_rate" | "video_views" | "profile_visits" | "link_clicks" | "leads" | "conversions" | "revenue" | "custom";
            /** Metric Label */
            metric_label?: string | null;
            /** Name */
            name: string;
            /**
             * Starts On
             * Format: date
             */
            starts_on: string;
            /**
             * Status
             * @default active
             * @enum {string}
             */
            status: "draft" | "active";
            /** Target Value */
            target_value: number | string;
            /**
             * Unit
             * @enum {string}
             */
            unit: "count" | "percent" | "currency" | "ratio";
        };
        /** GoalList */
        GoalList: {
            /** Items */
            items: components["schemas"]["GoalOut"][];
        };
        /** GoalOut */
        GoalOut: {
            /** Archived At */
            archived_at: string | null;
            /** Baseline Null Reason */
            baseline_null_reason: ("not_measured_yet" | "not_available") | null;
            /** Baseline Value */
            baseline_value: string | null;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Currency */
            currency: string | null;
            /**
             * Data Source
             * @enum {string}
             */
            data_source: "instagram_insights" | "meta_ads" | "web_analytics" | "crm" | "ecommerce" | "manual" | "other";
            /**
             * Direction
             * @enum {string}
             */
            direction: "increase" | "decrease";
            /**
             * Due On
             * Format: date
             */
            due_on: string;
            /**
             * Goal Type
             * @enum {string}
             */
            goal_type: "awareness" | "engagement" | "audience_growth" | "traffic" | "leads" | "sales" | "retention" | "other";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Metric
             * @enum {string}
             */
            metric: "reach" | "impressions" | "followers" | "engagement_rate" | "video_views" | "profile_visits" | "link_clicks" | "leads" | "conversions" | "revenue" | "custom";
            /** Metric Label */
            metric_label: string | null;
            /** Name */
            name: string;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /**
             * Starts On
             * Format: date
             */
            starts_on: string;
            /**
             * Status
             * @enum {string}
             */
            status: "draft" | "active" | "achieved" | "missed" | "archived";
            /** Target Value */
            target_value: string;
            /**
             * Unit
             * @enum {string}
             */
            unit: "count" | "percent" | "currency" | "ratio";
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /**
         * GoalRules
         * @description Allowed combinations for goals; the server still validates every goal.
         */
        GoalRules: {
            /** Metrics For Goal Type */
            metrics_for_goal_type: {
                [key: string]: string[];
            };
            /** Sources For Metric */
            sources_for_metric: {
                [key: string]: string[];
            };
            /** Units For Metric */
            units_for_metric: {
                [key: string]: string[];
            };
        };
        /** GoalUpdate */
        GoalUpdate: {
            /** Baseline Null Reason */
            baseline_null_reason?: ("not_measured_yet" | "not_available") | null;
            /** Baseline Value */
            baseline_value?: number | string | null;
            /** Currency */
            currency?: string | null;
            /** Data Source */
            data_source?: ("instagram_insights" | "meta_ads" | "web_analytics" | "crm" | "ecommerce" | "manual" | "other") | null;
            /** Direction */
            direction?: ("increase" | "decrease") | null;
            /** Due On */
            due_on?: string | null;
            /** Goal Type */
            goal_type?: ("awareness" | "engagement" | "audience_growth" | "traffic" | "leads" | "sales" | "retention" | "other") | null;
            /** Metric */
            metric?: ("reach" | "impressions" | "followers" | "engagement_rate" | "video_views" | "profile_visits" | "link_clicks" | "leads" | "conversions" | "revenue" | "custom") | null;
            /** Metric Label */
            metric_label?: string | null;
            /** Name */
            name?: string | null;
            /** Starts On */
            starts_on?: string | null;
            /** Status */
            status?: ("draft" | "active" | "achieved" | "missed") | null;
            /** Target Value */
            target_value?: number | string | null;
            /** Unit */
            unit?: ("count" | "percent" | "currency" | "ratio") | null;
            /** Version */
            version: number;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HandoffOut */
        HandoffOut: {
            /**
             * Contact Id
             * Format: uuid
             */
            contact_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /** Reason */
            reason: string;
            /**
             * Status
             * @constant
             */
            status: "open";
        };
        /** Health */
        Health: {
            /** Status */
            status: string;
            /** Version */
            version: string;
        };
        /** InstagramAccountCandidate */
        InstagramAccountCandidate: {
            /** Id */
            id: string;
            /** Username */
            username: string;
        };
        /** InstagramAccountChoice */
        InstagramAccountChoice: {
            /** Ig User Id */
            ig_user_id: string;
        };
        /** InstagramAuthorization */
        InstagramAuthorization: {
            /** Authorization Url */
            authorization_url: string;
            /** Expires In Seconds */
            expires_in_seconds: number;
            /**
             * Mode
             * @enum {string}
             */
            mode: "mock" | "live";
        };
        /**
         * InstagramConnectionOut
         * @description Never contains a token.
         */
        InstagramConnectionOut: {
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Candidates */
            candidates: components["schemas"]["InstagramAccountCandidate"][];
            /** Connected At */
            connected_at: string | null;
            /** Connected Via Invitation */
            connected_via_invitation: boolean;
            /** Disconnected At */
            disconnected_at: string | null;
            /** Ig User Id */
            ig_user_id: string | null;
            /** Insights Permission */
            insights_permission: boolean;
            /** Last Error */
            last_error: string | null;
            /** Last Sync Job Id */
            last_sync_job_id: string | null;
            /** Last Synced At */
            last_synced_at: string | null;
            /** Mode */
            mode: ("mock" | "live") | null;
            pending_replacement?: components["schemas"]["InstagramPendingReplacement"] | null;
            /** Profile */
            profile: {
                [key: string]: unknown;
            } | null;
            /**
             * Read Only
             * @constant
             */
            read_only: true;
            /** Scopes */
            scopes: string[];
            /** Source */
            source: ("mock" | "live") | null;
            /**
             * Status
             * @enum {string}
             */
            status: "not_connected" | "needs_account_choice" | "connected" | "reauthorization_required" | "disconnected";
            /** Token Expires At */
            token_expires_at: string | null;
            /** Token Expiry Known */
            token_expiry_known: boolean;
            /** Username */
            username: string | null;
        };
        /** InstagramCoverageGap */
        InstagramCoverageGap: {
            /**
             * Code
             * @enum {string}
             */
            code: "never_imported" | "not_exhausted" | "provider_count_mismatch" | "provider_limit_10k" | "insights_older_than_retention" | "insights_permission_not_granted" | "items_skipped";
            /** Count */
            count: number | null;
        };
        /** InstagramCoverageOut */
        InstagramCoverageOut: {
            /** By Product Type */
            by_product_type: {
                [key: string]: number;
            };
            /** Gaps */
            gaps: components["schemas"]["InstagramCoverageGap"][];
            /** Newest Posted At */
            newest_posted_at: string | null;
            /** Oldest Posted At */
            oldest_posted_at: string | null;
            /** Provider Media Count */
            provider_media_count: number | null;
            /** Stored Total */
            stored_total: number;
            /** Unavailable */
            unavailable: components["schemas"]["InstagramUnavailableCount"][];
        };
        /** InstagramHistoryCancelled */
        InstagramHistoryCancelled: {
            import: components["schemas"]["InstagramImportOut"];
        };
        /** InstagramHistoryStart */
        InstagramHistoryStart: {
            /** Max Items */
            max_items?: number | null;
            /**
             * Restart
             * @default false
             */
            restart: boolean;
        };
        /** InstagramHistoryStarted */
        InstagramHistoryStarted: {
            /** Already Running */
            already_running: boolean;
            import: components["schemas"]["InstagramImportOut"];
        };
        /** InstagramHistoryView */
        InstagramHistoryView: {
            coverage: components["schemas"]["InstagramCoverageOut"];
            import: components["schemas"]["InstagramImportOut"] | null;
        };
        /** InstagramImportOut */
        InstagramImportOut: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Error Code */
            error_code: string | null;
            /** Exhausted */
            exhausted: boolean;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Item Limit */
            item_limit: number;
            /** Items New */
            items_new: number;
            /** Items Seen */
            items_seen: number;
            /** Items Skipped */
            items_skipped: number;
            /** Items Updated */
            items_updated: number;
            /** Job Id */
            job_id: string | null;
            /** Job Status */
            job_status: ("queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter") | null;
            /** Newest Posted At */
            newest_posted_at: string | null;
            /** Oldest Posted At */
            oldest_posted_at: string | null;
            /** Page Size */
            page_size: number;
            /** Pages Done */
            pages_done: number;
            /** Pause Reason */
            pause_reason: ("item_limit" | "attempts_exhausted") | null;
            /** Progress Percent */
            progress_percent: number | null;
            /** Provider Media Count */
            provider_media_count: number | null;
            /** Rate Limit Hits */
            rate_limit_hits: number;
            /** Resumable */
            resumable: boolean;
            /** Run Items */
            run_items: number;
            /** Runs */
            runs: number;
            /** Started At */
            started_at: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "waiting" | "paused" | "completed" | "cancelled" | "failed";
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * InstagramLinkCreate
         * @description A client connection link; it expires after this many hours.
         */
        InstagramLinkCreate: {
            /**
             * Expires In Hours
             * @default 72
             */
            expires_in_hours: number;
        };
        /** InstagramLinkCreated */
        InstagramLinkCreated: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Status
             * @constant
             */
            status: "pending";
            /** Url */
            url: string;
        };
        /**
         * InstagramLinkInfo
         * @description What the client's page shows. An unknown link has only ``status``.
         */
        InstagramLinkInfo: {
            /** Brand Name */
            brand_name?: string | null;
            /** Expires At */
            expires_at?: string | null;
            /** Mode */
            mode?: ("mock" | "live") | null;
            /** Organization Name */
            organization_name?: string | null;
            /** Permissions */
            permissions?: string[] | null;
            /** Read Only */
            read_only?: true | null;
            /**
             * Status
             * @enum {string}
             */
            status: "invalid" | "pending" | "expired" | "revoked" | "used";
        };
        /** InstagramLinkList */
        InstagramLinkList: {
            /** Items */
            items: components["schemas"]["InstagramLinkOut"][];
        };
        /**
         * InstagramLinkOut
         * @description A client connection link. Never contains its secret.
         */
        InstagramLinkOut: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Last Outcome */
            last_outcome: string | null;
            /** Last Outcome At */
            last_outcome_at: string | null;
            /** Opened At */
            opened_at: string | null;
            /** Revoked At */
            revoked_at: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "used" | "expired" | "revoked";
            /** Used At */
            used_at: string | null;
        };
        /**
         * InstagramLinkResult
         * @description How this browser's last authorization from a link ended. ``outcome``
         *     adds, for a link that would replace an existing connection:
         *     ``awaiting_approval`` (the agency has not decided; ``username`` or
         *     ``accounts`` name what this browser authorized), then ``connected`` /
         *     ``choose_account`` once approved, or ``not_approved`` once rejected,
         *     expired or superseded.
         */
        InstagramLinkResult: {
            /** Accounts */
            accounts?: string[] | null;
            /** Brand Name */
            brand_name?: string | null;
            /** Can Retry */
            can_retry?: boolean | null;
            /** Connection Status */
            connection_status?: string | null;
            /** Organization Name */
            organization_name?: string | null;
            /** Outcome */
            outcome: string;
            /** Read Only */
            read_only?: true | null;
            /** Username */
            username?: string | null;
        };
        /**
         * InstagramLinkToken
         * @description The secret of a client connection link, as the page read it from the
         *     address fragment. Travels in the body, never in an address.
         */
        InstagramLinkToken: {
            /** Token */
            token: string;
        };
        /** InstagramMediaList */
        InstagramMediaList: {
            /** Items */
            items: components["schemas"]["InstagramMediaOut"][];
            /** Total */
            total: number;
        };
        /** InstagramMediaOut */
        InstagramMediaOut: {
            /** Caption */
            caption: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Ig Media Id */
            ig_media_id: string;
            /** Media Product Type */
            media_product_type: string | null;
            /** Media Type */
            media_type: string | null;
            /** Metrics */
            metrics: {
                [key: string]: number | null;
            };
            /** Permalink */
            permalink: string | null;
            /** Posted At */
            posted_at: string | null;
            /**
             * Source
             * @enum {string}
             */
            source: "mock" | "live";
            /**
             * Synced At
             * Format: date-time
             */
            synced_at: string;
            /** Unavailable */
            unavailable: {
                [key: string]: string;
            };
        };
        /**
         * InstagramPendingReplacement
         * @description A client's authorization from a link that would replace the brand's
         *     current connection, waiting for a member's approval. Never contains a
         *     token. Shown only to members allowed ``instagram:connect``.
         */
        InstagramPendingReplacement: {
            /** Current Status */
            current_status: ("not_connected" | "needs_account_choice" | "connected" | "reauthorization_required" | "disconnected") | null;
            /** Current Username */
            current_username: string | null;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Imports To Delete */
            imports_to_delete: number;
            /**
             * Invitation Id
             * Format: uuid
             */
            invitation_id: string;
            /** Media To Delete */
            media_to_delete: number;
            /** Needs Account Choice */
            needs_account_choice: boolean;
            /** Proposed Accounts */
            proposed_accounts: components["schemas"]["InstagramAccountCandidate"][];
            /**
             * Requested At
             * Format: date-time
             */
            requested_at: string;
        };
        /** InstagramSyncSubmitted */
        InstagramSyncSubmitted: {
            /** Already Running */
            already_running: boolean;
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter";
        };
        /** InstagramUnavailableCount */
        InstagramUnavailableCount: {
            /** Count */
            count: number;
            /** Metric */
            metric: string;
            /** Reason */
            reason: string;
        };
        /** InvitationAccepted */
        InvitationAccepted: {
            /** Ok */
            ok: boolean;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
        };
        /** InvitationCreate */
        InvitationCreate: {
            /** Email */
            email: string;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
        };
        /** InvitationCreated */
        InvitationCreated: {
            /** Accepted At */
            accepted_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Email */
            email: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Revoked At */
            revoked_at: string | null;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "accepted" | "revoked" | "expired";
            /** Token */
            token: string;
        };
        /** InvitationList */
        InvitationList: {
            /** Items */
            items: components["schemas"]["InvitationOut"][];
        };
        /** InvitationOut */
        InvitationOut: {
            /** Accepted At */
            accepted_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Email */
            email: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Revoked At */
            revoked_at: string | null;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
            /**
             * Status
             * @enum {string}
             */
            status: "pending" | "accepted" | "revoked" | "expired";
        };
        /** InvitationPreview */
        InvitationPreview: {
            /** Account Exists */
            account_exists: boolean;
            /** Email */
            email: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /** Organization Name */
            organization_name: string;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
        };
        /** InvitationRegister */
        InvitationRegister: {
            /** Display Name */
            display_name: string;
            /** Password */
            password: string;
            /** Token */
            token: string;
        };
        /** InvitationToken */
        InvitationToken: {
            /** Token */
            token: string;
        };
        /** JobCancelResult */
        JobCancelResult: {
            /** Attempt */
            attempt: number;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /**
             * Cancel Outcome
             * @enum {string}
             */
            cancel_outcome: "cancelled" | "cancel_requested" | "already_requested";
            /** Cancel Requested At */
            cancel_requested_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By
             * Format: uuid
             */
            created_by: string;
            /** Error */
            error: {
                [key: string]: unknown;
            } | null;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Input */
            input: {
                [key: string]: unknown;
            };
            /**
             * Kind
             * @enum {string}
             */
            kind: "brand_snapshot" | "structured_summary" | "evidence_brief" | "conversation_flow" | "instagram_sync" | "instagram_history";
            /** Max Attempts */
            max_attempts: number;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Progress */
            progress: number;
            /** Progress Stage */
            progress_stage: string | null;
            /** Schema Version */
            schema_version: string;
            /** Started At */
            started_at: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter";
        };
        /** JobCreate */
        JobCreate: {
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Goal Id */
            goal_id?: string | null;
            input?: components["schemas"]["StructuredSummaryInput"] | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "brand_snapshot" | "structured_summary" | "evidence_brief";
        };
        /** JobList */
        JobList: {
            /** Items */
            items: components["schemas"]["JobOut"][];
        };
        /** JobOut */
        JobOut: {
            /** Attempt */
            attempt: number;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Cancel Requested At */
            cancel_requested_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By
             * Format: uuid
             */
            created_by: string;
            /** Error */
            error: {
                [key: string]: unknown;
            } | null;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Input */
            input: {
                [key: string]: unknown;
            };
            /**
             * Kind
             * @enum {string}
             */
            kind: "brand_snapshot" | "structured_summary" | "evidence_brief" | "conversation_flow" | "instagram_sync" | "instagram_history";
            /** Max Attempts */
            max_attempts: number;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Progress */
            progress: number;
            /** Progress Stage */
            progress_stage: string | null;
            /** Schema Version */
            schema_version: string;
            /** Started At */
            started_at: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter";
        };
        /** JobResultOut */
        JobResultOut: {
            /** Attempt */
            attempt: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /** Result */
            result: {
                [key: string]: unknown;
            };
            /** Result Hash */
            result_hash: string;
            /** Schema Version */
            schema_version: string;
        };
        /** JobSubmitted */
        JobSubmitted: {
            /** Attempt */
            attempt: number;
            /**
             * Brand Id
             * Format: uuid
             */
            brand_id: string;
            /** Cancel Requested At */
            cancel_requested_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By
             * Format: uuid
             */
            created_by: string;
            /** Error */
            error: {
                [key: string]: unknown;
            } | null;
            /** Finished At */
            finished_at: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Idempotent Replay */
            idempotent_replay: boolean;
            /** Input */
            input: {
                [key: string]: unknown;
            };
            /**
             * Kind
             * @enum {string}
             */
            kind: "brand_snapshot" | "structured_summary" | "evidence_brief" | "conversation_flow" | "instagram_sync" | "instagram_history";
            /** Max Attempts */
            max_attempts: number;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Progress */
            progress: number;
            /** Progress Stage */
            progress_stage: string | null;
            /** Schema Version */
            schema_version: string;
            /** Started At */
            started_at: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "queued" | "running" | "cancel_requested" | "retry_wait" | "succeeded" | "failed" | "cancelled" | "dead_letter";
        };
        /** LedgerEntryOut */
        LedgerEntryOut: {
            /** Actor Label */
            actor_label: string;
            /** Amount */
            amount: string | null;
            /** Amount Kind */
            amount_kind: ("estimate" | "actual") | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Currency */
            currency: string | null;
            /**
             * Entry Type
             * @enum {string}
             */
            entry_type: "reserved" | "dispatched" | "settled" | "released" | "reconciliation_required";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Reason */
            reason: string | null;
            /**
             * Reservation Id
             * Format: uuid
             */
            reservation_id: string;
        };
        /** LedgerList */
        LedgerList: {
            /** Items */
            items: components["schemas"]["LedgerEntryOut"][];
        };
        /** LoginRequest */
        LoginRequest: {
            /** Email */
            email: string;
            /** Password */
            password: string;
        };
        /** LogoutAllResult */
        LogoutAllResult: {
            /** Ok */
            ok: boolean;
            /** Revoked Sessions */
            revoked_sessions: number;
        };
        /** MeOut */
        MeOut: {
            /** Csrf Token */
            csrf_token: string;
            /** Memberships */
            memberships: components["schemas"]["MembershipOut"][];
            user: components["schemas"]["UserOut"];
        };
        /** MemberList */
        MemberList: {
            /** Invitable Roles */
            invitable_roles: ("owner" | "admin" | "editor" | "reviewer" | "viewer")[];
            /** Items */
            items: components["schemas"]["MemberOut"][];
        };
        /** MemberOut */
        MemberOut: {
            /** Assignable Roles */
            assignable_roles: ("owner" | "admin" | "editor" | "reviewer" | "viewer")[];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Display Name */
            display_name: string;
            /** Email */
            email: string;
            /** Is Self */
            is_self: boolean;
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
            /**
             * Status
             * @enum {string}
             */
            status: "active" | "revoked";
            /** Updated At */
            updated_at: string | null;
            /** User Active */
            user_active: boolean;
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
        };
        /** MemberUpdate */
        MemberUpdate: {
            /** Role */
            role?: ("owner" | "admin" | "editor" | "reviewer" | "viewer") | null;
            /** Status */
            status?: ("active" | "revoked") | null;
        };
        /** MembershipOut */
        MembershipOut: {
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Organization Name */
            organization_name: string;
            /** Organization Slug */
            organization_slug: string;
            /** Permissions */
            permissions: string[];
            /**
             * Role
             * @enum {string}
             */
            role: "owner" | "admin" | "editor" | "reviewer" | "viewer";
        };
        /** Ok */
        Ok: {
            /** Ok */
            ok: boolean;
        };
        /** PasswordChange */
        PasswordChange: {
            /** Current Password */
            current_password: string;
            /** New Password */
            new_password: string;
        };
        /** ReplyIntentOut */
        ReplyIntentOut: {
            /** Body */
            body: string;
            /**
             * Channel
             * @constant
             */
            channel: "instagram_private_reply";
            /** Contact Id */
            contact_id: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /** Flow Name */
            flow_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /** Node Id */
            node_id: string;
            /** Policy */
            policy: {
                [key: string]: unknown;
            };
            /**
             * Status
             * @constant
             */
            status: "simulated";
            /**
             * Transport
             * @constant
             */
            transport: "fake";
            /** Transport Ref */
            transport_ref: string;
        };
        /** ReservationList */
        ReservationList: {
            /** Items */
            items: components["schemas"]["ReservationOut"][];
        };
        /** ReservationOut */
        ReservationOut: {
            /** Actor Label */
            actor_label: string;
            /** Actual Amount */
            actual_amount: string | null;
            /** Amount Reserved */
            amount_reserved: string;
            /**
             * Budget Id
             * Format: uuid
             */
            budget_id: string;
            /** Closed At */
            closed_at: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Currency */
            currency: string;
            /** Description */
            description: string | null;
            /** Dispatched At */
            dispatched_at: string | null;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Job Id */
            job_id: string | null;
            /**
             * Provider Identity Scheme
             * @enum {string}
             */
            provider_identity_scheme: "reservation_v1" | "legacy_operation_key";
            /** Provider Operation Id */
            provider_operation_id: string;
            /** Request Fingerprint Version */
            request_fingerprint_version: ("v1" | "v2") | null;
            /** Resolution Note */
            resolution_note: string | null;
            /** Resolution Reason */
            resolution_reason: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "reserved" | "settled" | "released" | "reconciliation_required";
        };
        /** ReservationResolve */
        ReservationResolve: {
            /** Actual Amount */
            actual_amount?: number | string | null;
            /** Note */
            note: string;
            /**
             * Resolution
             * @enum {string}
             */
            resolution: "settled" | "released";
        };
        /**
         * StructuredSummaryInput
         * @description Input of a ``structured_summary`` job. The ``fake_*`` fields are
         *     simulated-outcome controls of the deterministic fake provider, for tests
         *     and demos; they are accepted only while that provider is the configured
         *     one and mean nothing to any other provider.
         */
        StructuredSummaryInput: {
            /**
             * Deadline Seconds
             * @default 5
             */
            deadline_seconds: number;
            /**
             * Fake Behavior
             * @enum {string}
             */
            fake_behavior: "ok" | "ok_usage_unavailable" | "invalid_json" | "schema_mismatch" | "timeout" | "auth_required" | "rate_limited" | "unavailable" | "hang";
            /**
             * Fake Fail Attempts
             * @default 0
             */
            fake_fail_attempts: number;
            /**
             * Fake Report Model
             * @default true
             */
            fake_report_model: boolean;
            /**
             * Fake Retry After Seconds
             * @default 0
             */
            fake_retry_after_seconds: number;
            /** Requested Model */
            requested_model?: string | null;
        };
        /**
         * SyntheticCommentCreate
         * @description One invented Instagram comment. No field is read from Instagram.
         */
        SyntheticCommentCreate: {
            /** Author Id */
            author_id: string;
            /** Author Username */
            author_username: string;
            /** Comment Id */
            comment_id: string;
            eligibility: components["schemas"]["SyntheticEligibility"];
            /** External Event Id */
            external_event_id: string;
            /** Post Id */
            post_id: string;
            /** Text */
            text: string;
        };
        /**
         * SyntheticEligibility
         * @description Facts the messaging policy gate reads. In this slice they are stated by
         *     whoever builds the synthetic event; nothing measures them.
         */
        SyntheticEligibility: {
            /** Comment Age Hours */
            comment_age_hours: number;
            /**
             * Commenter Is Account
             * @default false
             */
            commenter_is_account: boolean;
            /** Messaging Enabled */
            messaging_enabled: boolean;
        };
        /** UsageEventList */
        UsageEventList: {
            /** Items */
            items: components["schemas"]["UsageEventOut"][];
        };
        /** UsageEventOut */
        UsageEventOut: {
            /** Attempt */
            attempt: number;
            /** Cost Amount */
            cost_amount: string | null;
            /** Cost Currency */
            cost_currency: string | null;
            /** Cost Kind */
            cost_kind: ("actual" | "estimated" | "allocated") | null;
            /** Cost Null Reason */
            cost_null_reason: string | null;
            /** Cpu System Ms */
            cpu_system_ms: number | null;
            /** Cpu User Ms */
            cpu_user_ms: number | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Duration Ms */
            duration_ms: number | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Input Tokens */
            input_tokens: number | null;
            /**
             * Job Id
             * Format: uuid
             */
            job_id: string;
            /** Kind */
            kind: string;
            /** Model */
            model: string | null;
            /**
             * Organization Id
             * Format: uuid
             */
            organization_id: string;
            /** Outcome */
            outcome: string;
            /** Output Tokens */
            output_tokens: number | null;
            /** Peak Memory Bytes */
            peak_memory_bytes: number | null;
            /** Provider */
            provider: string | null;
            /** Requested Model */
            requested_model: string | null;
            /** Resources Null Reason */
            resources_null_reason: string | null;
            /** Tokens Null Reason */
            tokens_null_reason: string | null;
            /** Usage Source */
            usage_source: string;
        };
        /** UserOut */
        UserOut: {
            /** Display Name */
            display_name: string;
            /** Email */
            email: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /** VersionOnly */
        VersionOnly: {
            /** Version */
            version: number;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MeOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_v1_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Ok"];
                };
            };
        };
    };
    logout_all_api_v1_auth_logout_all_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LogoutAllResult"];
                };
            };
        };
    };
    me_api_v1_auth_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MeOut"];
                };
            };
        };
    };
    change_password_api_v1_auth_password_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PasswordChange"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LogoutAllResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_goal_rules_api_v1_goal_rules_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalRules"];
                };
            };
        };
    };
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Health"];
                };
            };
        };
    };
    accept_invitation_api_v1_invitations_accept_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvitationToken"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvitationAccepted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lookup_invitation_api_v1_invitations_lookup_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvitationToken"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvitationPreview"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    register_from_invitation_api_v1_invitations_register_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvitationRegister"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Ok"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    inspect_link_api_v1_meta_client_link_inspect_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InstagramLinkToken"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramLinkInfo"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    link_result_api_v1_meta_client_link_result_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramLinkResult"];
                };
            };
        };
    };
    start_from_link_api_v1_meta_client_link_start_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InstagramLinkToken"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramAuthorization"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_asset_api_v1_orgs__org_id__assets__asset_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                asset_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssetOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_asset_api_v1_orgs__org_id__assets__asset_id__content_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                asset_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_audit_events_api_v1_orgs__org_id__audit_events_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuditEventList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_brands_api_v1_orgs__org_id__brands_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BrandList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_brand_api_v1_orgs__org_id__brands_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BrandCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BrandOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_brand_api_v1_orgs__org_id__brands__brand_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BrandOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_brand_api_v1_orgs__org_id__brands__brand_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BrandUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BrandOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_assets_api_v1_orgs__org_id__brands__brand_id__assets_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssetList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_asset_api_v1_orgs__org_id__brands__brand_id__assets_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AssetOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_events_api_v1_orgs__org_id__brands__brand_id__conversation_events_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationEventList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_synthetic_comment_api_v1_orgs__org_id__brands__brand_id__conversation_events_synthetic_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SyntheticCommentCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationEventSubmitted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_goals_api_v1_orgs__org_id__brands__brand_id__goals_get: {
        parameters: {
            query?: {
                include_archived?: boolean;
            };
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_goal_api_v1_orgs__org_id__brands__brand_id__goals_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GoalCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                goal_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                goal_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GoalUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    archive_goal_api_v1_orgs__org_id__brands__brand_id__goals__goal_id__archive_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                goal_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VersionOnly"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GoalOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_connection_api_v1_orgs__org_id__brands__brand_id__instagram_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramConnectionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_connection_api_v1_orgs__org_id__brands__brand_id__instagram_connect_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramAuthorization"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    disconnect_api_v1_orgs__org_id__brands__brand_id__instagram_disconnect_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramConnectionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramHistoryView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["InstagramHistoryStart"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramHistoryStarted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_history_api_v1_orgs__org_id__brands__brand_id__instagram_history_cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramHistoryCancelled"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_links_api_v1_orgs__org_id__brands__brand_id__instagram_invitations_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramLinkList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_link_api_v1_orgs__org_id__brands__brand_id__instagram_invitations_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: {
            content: {
                "application/json": components["schemas"]["InstagramLinkCreate"] | null;
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramLinkCreated"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    revoke_link_api_v1_orgs__org_id__brands__brand_id__instagram_invitations__invitation_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                invitation_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramLinkOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_media_api_v1_orgs__org_id__brands__brand_id__instagram_media_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramMediaList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    approve_replacement_api_v1_orgs__org_id__brands__brand_id__instagram_pending_replacement__replacement_id__approve_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                replacement_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramConnectionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reject_replacement_api_v1_orgs__org_id__brands__brand_id__instagram_pending_replacement__replacement_id__reject_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                replacement_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramConnectionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    select_account_api_v1_orgs__org_id__brands__brand_id__instagram_select_account_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InstagramAccountChoice"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramConnectionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_sync_api_v1_orgs__org_id__brands__brand_id__instagram_sync_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                brand_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstagramSyncSubmitted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resolve_reservation_api_v1_orgs__org_id__budget_reservations__reservation_id__resolve_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                reservation_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReservationResolve"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReservationOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_budgets_api_v1_orgs__org_id__budgets_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BudgetList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_budget_api_v1_orgs__org_id__budgets_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BudgetCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BudgetOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_budget_api_v1_orgs__org_id__budgets__budget_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                budget_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BudgetUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BudgetOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_ledger_api_v1_orgs__org_id__budgets__budget_id__ledger_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path: {
                budget_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LedgerList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_reservations_api_v1_orgs__org_id__budgets__budget_id__reservations_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path: {
                budget_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReservationList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_trace_api_v1_orgs__org_id__conversation_events__event_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                event_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationTrace"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_invitations_api_v1_orgs__org_id__invitations_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvitationList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_invitation_api_v1_orgs__org_id__invitations_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvitationCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvitationCreated"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    revoke_invitation_api_v1_orgs__org_id__invitations__invitation_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                invitation_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvitationOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_jobs_api_v1_orgs__org_id__jobs_get: {
        parameters: {
            query?: {
                brand_id?: string | null;
                kind?: ("brand_snapshot" | "structured_summary" | "evidence_brief" | "conversation_flow" | "instagram_sync" | "instagram_history") | null;
                limit?: number;
            };
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_job_api_v1_orgs__org_id__jobs_post: {
        parameters: {
            query?: never;
            header: {
                "idempotency-key": string;
            };
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["JobCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobSubmitted"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_job_api_v1_orgs__org_id__jobs__job_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_job_api_v1_orgs__org_id__jobs__job_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobCancelResult"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_events_api_v1_orgs__org_id__jobs__job_id__events_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuditEventList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_job_result_api_v1_orgs__org_id__jobs__job_id__result_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobResultOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_usage_api_v1_orgs__org_id__jobs__job_id__usage_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UsageEventList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_members_api_v1_orgs__org_id__members_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MemberList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_member_api_v1_orgs__org_id__members__user_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
                org_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MemberUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MemberOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_usage_events_api_v1_orgs__org_id__usage_events_get: {
        parameters: {
            query?: {
                limit?: number;
            };
            header?: never;
            path: {
                org_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UsageEventList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
