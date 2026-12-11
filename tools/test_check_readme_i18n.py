"""Self-check for check_readme_i18n.payload: placeholders may change, commands may not."""

from check_readme_i18n import payload

EN = "Run `/nick [name]`.\n\n```text\n/nick YourNick\n# Classic ZX\nnick=MyNick\n```\n"
assert payload(EN) == payload(
    EN.replace("[name]", "[nombre]")
    .replace("YourNick", "TuNick")
    .replace("# Classic ZX", "# ZX Classic")
    .replace("MyNick", "MiNick")
)
for broken in (
    EN.replace("`/nick [name]`", "`/nik [name]`"),
    EN.replace("/nick YourNick", "/name YourNick"),
    EN.replace("nick=MyNick", "nickname=MyNick"),
    EN.replace("# Classic ZX\n", ""),
):
    assert payload(broken) != payload(EN), broken
print("check_readme_i18n self-check PASS")
