from mockint import hosting


def test_hosted_flag_reads_secrets_and_strings():
    assert hosting.is_hosted({"HOSTED": True})
    assert hosting.is_hosted({"HOSTED": "yes"})
    assert not hosting.is_hosted({"HOSTED": "false"})


def test_login_matches_case_insensitive_username_only():
    users = hosting.accounts({"users": {"Datha": "s3cret"}})
    assert hosting.check_login(" DATHA ", "s3cret", users) == "datha"
    assert hosting.check_login("datha", "wrong", users) is None
    assert hosting.check_login("datha", "", users) is None
    assert hosting.check_login("nobody", "s3cret", users) is None


def test_admins_accept_list_or_comma_string():
    assert hosting.admins({"ADMIN_USERS": ["Datha"]}) == {"datha"}
    assert hosting.admins({"ADMIN_USERS": "a, b"}) == {"a", "b"}


def test_export_copies_turn_secrets_without_overwriting():
    env = {"LLM_MODEL": "kept"}
    hosting.export_to_env({"CLOUDFLARE_TURN_KEY_ID": "id", "LLM_MODEL": "new", "GROQ_API_KEY": "gsk_x"}, env)
    assert env == {"LLM_MODEL": "kept", "CLOUDFLARE_TURN_KEY_ID": "id"}


def test_turn_needs_both_halves_of_a_pair():
    assert not hosting.turn_configured({"CLOUDFLARE_TURN_KEY_ID": "id"})
    assert hosting.turn_configured({"CLOUDFLARE_TURN_KEY_ID": "id", "CLOUDFLARE_TURN_KEY_API_TOKEN": "t"})
    assert hosting.turn_configured({"TWILIO_ACCOUNT_SID": "s", "TWILIO_AUTH_TOKEN": "t"})


def test_groq_key_shape():
    assert hosting.looks_like_groq_key("gsk_" + "a" * 40)
    assert not hosting.looks_like_groq_key("sk-abc")
