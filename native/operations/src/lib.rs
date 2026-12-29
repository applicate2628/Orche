//! Candidate native operation seams. No process, publication, or install authority.

#[cfg(feature = "publication-match")]
pub use orche_publication_match::protocol as publication_match;

#[path = "publication/git_batch.rs"]
mod git_batch;
#[path = "publication/git_identity.rs"]
mod git_identity;

pub use git_batch::{FrameError, Limits, ObjectKind, read_frame};
pub use git_identity::{
    BatchRequestError, BatchSession, ObjectFormat, VerifiedObject, VerifiedReadError,
    VerifiedStagedObject, read_verified_object,
};

#[path = "publication/line_index.rs"]
mod line_index;
pub use line_index::{LineSpan, index_text, normalize_and_index, normalize_staged_text};

#[cfg(windows)]
#[path = "publication/mapped_stage_windows.rs"]
mod mapped_stage_windows;
#[cfg(windows)]
pub use mapped_stage_windows::{MappedStageDirectory, MappedStagedText};

#[cfg(windows)]
mod transfer_copy;
#[cfg(windows)]
pub use transfer_copy::{
    CopyMode, PublishedStep, Receipt as CopyReceipt, Stop as CopyError, copy_private_tree,
};

// Pure observation only; this does not grant authority to install or recover.
#[path = "hotship/journal.rs"]
pub mod hotship;

mod preview;
pub use preview::{Requirements, preview_read_only};

#[cfg(feature = "native-dispatcher")]
#[path = "preview/route.rs"]
mod route;
#[cfg(feature = "native-dispatcher")]
pub use preview::review::{ReviewProgress, assemble_review};
#[cfg(feature = "native-dispatcher")]
pub use route::{
    preview_bound_route, preview_route, preview_route_with_constraints, preview_route_with_skill,
};
