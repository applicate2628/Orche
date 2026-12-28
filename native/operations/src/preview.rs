//! Source-only comparison with the ordinary resolver's read-only scope.
//! The Lead supplies the requested result. This operation never chooses a
//! role, grants access, opens material or dispatches an invocation.

#[derive(Debug, PartialEq, Eq)]
pub struct Requirements {
    pub effect: &'static str,
    pub evidence: &'static str,
}

pub(crate) fn read_only_requirements(output: &str) -> Result<Requirements, &'static str> {
    let requirements = match output {
        "conversation" => Requirements {
            effect: "none",
            evidence: "conversation",
        },
        "document-review" => Requirements {
            effect: "read-selected-material",
            evidence: "source-references",
        },
        "inspection" => Requirements {
            effect: "read-scoped-state",
            evidence: "observations",
        },
        "code-change" => return Err("write-required"),
        _ => return Err("unknown-output"),
    };
    Ok(requirements)
}

/// Inspect one candidate's policy mutation class under a fixed read-only
/// ceiling. A match still requires the caller's data and tool permissions.
pub fn preview_read_only(output: &str, mutation: &str) -> Result<Requirements, &'static str> {
    let requirements = read_only_requirements(output)?;
    match mutation {
        "read-only" => Ok(requirements),
        "bounded-write" => Err("read-only-scope"),
        _ => Err("invalid-mutation-class"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_read_only_role_cannot_turn_an_edit_or_ambiguous_request_into_a_read() {
        for mutation in ["read-only", "bounded-write"] {
            assert_eq!(
                preview_read_only("code-change", mutation),
                Err("write-required")
            );
            assert_eq!(preview_read_only("", mutation), Err("unknown-output"));
        }
        for output in ["conversation", "document-review", "inspection"] {
            assert_eq!(
                preview_read_only(output, "bounded-write"),
                Err("read-only-scope")
            );
            assert_eq!(
                preview_read_only(output, "read"),
                Err("invalid-mutation-class")
            );
        }
    }
}
