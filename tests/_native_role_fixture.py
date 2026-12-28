"""Construct a literal user pin independently of controls shipped in a stock role."""

def with_exact_role_pin(template: bytes, model: str, effort: str = "high") -> bytes:
    header, marker, instructions = template.partition(b"developer_instructions =")
    assert marker, "expected a native role template"
    other = b"".join(line for line in header.splitlines(keepends=True)
                     if not line.startswith((b"model =", b"model_reasoning_effort =")))
    return f'model = "{model}"\nmodel_reasoning_effort = "{effort}"\n'.encode() + other + marker + instructions
