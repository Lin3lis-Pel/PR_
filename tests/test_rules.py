"""The rules baseline: small hand-made diffs, one behaviour each. No benchmark case is used."""

from reviewer.configs import load_config
from reviewer.llm import NoLLM
from reviewer.review import review
from reviewer.rules import rules_review
from reviewer.schemas import Category, Side


def _diff(path: str, added: list[str], removed: list[str] | None = None) -> str:
    removed = removed or []
    lines = [f"-{text}" for text in removed] + [f"+{text}" for text in added]
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -1,{len(removed)} +1,{len(added)} @@\n" + "\n".join(lines) + "\n"
    )


def _found(diff: str) -> set[tuple[str, int, str]]:
    return {(f.category.value, f.line, f.side.value) for f in rules_review(diff)}


def test_logged_email_is_flagged() -> None:
    diff = _diff("app/views.py", ["def signup(user):", '    logger.info("new %s", user.email)'])
    assert _found(diff) == {("PII_LOGGING", 2, "new")}


def test_multi_line_log_call_with_request_body() -> None:
    diff = _diff("src/api.ts", ['logger.error("failed", {', "  payload: req.body,", "});"])
    assert _found(diff) == {("PII_LOGGING", 1, "new")}


def test_log_without_personal_data_is_quiet() -> None:
    assert _found(_diff("app/views.py", ['logger.info("order %s paid", order.pk)'])) == set()


def test_new_plain_column_is_flagged_once() -> None:
    diff = _diff(
        "customers/models.py",
        [
            "    phone_number = models.CharField(max_length=20)",
            "    date_of_birth = models.DateField()",
        ],
    )
    assert _found(diff) == {("PII_STORAGE", 1, "new")}


def test_encrypted_column_is_quiet() -> None:
    diff = _diff("customers/models.py", ["    backup_email = EncryptedEmailField(blank=True)"])
    assert _found(diff) == set()


def test_health_field_in_an_entity_is_flagged() -> None:
    diff = _diff(
        "src/Patient.java", ['    @Column(name = "diagnosis")', "    private String diagnosis;"]
    )
    assert _found(diff) == {("PII_STORAGE", 1, "new")}


def test_http_call_next_to_personal_data_is_a_transfer() -> None:
    diff = _diff(
        "integrations/crm.py",
        ['payload = {"email": customer.email}', "requests.post(URL, json=payload)"],
    )
    assert ("THIRD_PARTY_TRANSFER", 2, "new") in _found(diff)


def test_removed_anonymisation_is_flagged_on_the_old_side() -> None:
    diff = _diff("accounts/services.py", ["    pass"], removed=["    anonymise_orders(user)"])
    assert _found(diff) == {("ERASURE_REGRESSION", 1, "old")}


def test_moved_deletion_is_quiet() -> None:
    text = "    anonymise_orders(user)"
    diff = _diff("accounts/a.py", ["    pass"], removed=[text]) + _diff("accounts/b.py", [text])
    assert _found(diff) == set()


def test_soft_delete_replacing_a_delete_is_flagged_on_the_new_side() -> None:
    diff = _diff(
        "src/AccountService.java",
        ["        account.setDeleted(true);"],
        removed=["        accounts.delete(account);"],
    )
    assert _found(diff) == {("ERASURE_REGRESSION", 1, "new")}


def test_test_files_are_skipped() -> None:
    diff = _diff("tests/test_signup.py", ['    logger.info("x %s", user.email)'])
    assert _found(diff) == set()


def test_rules_config_makes_no_call() -> None:
    diff = _diff("app/views.py", ['logger.info("new %s", user.email)'])
    result = review(diff, config=load_config("rules_v1"), llm=NoLLM())
    assert result.calls == ()
    assert [f.category for f in result.findings] == [Category.PII_LOGGING]
    assert result.findings[0].side is Side.NEW
