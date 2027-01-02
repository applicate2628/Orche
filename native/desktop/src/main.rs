//! Inspect a piped snapshot or explicitly selected local projects.

use gpui_kit::{component::button::*, *};
use orche_desktop::live::{DEADLINE, Ledger, Pending, read_snapshot};
use orche_desktop::{Failure, Item, Navigation, Overview, Project, Read as Request, State};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::io::{self, IsTerminal};
use std::path::Path;
use std::rc::Rc;
use std::sync::mpsc;
use std::time::Duration;

struct Live {
    ledger: Ledger,
    roots: Vec<String>,
    pending: Rc<RefCell<Option<Pending>>>,
}

impl Live {
    fn request_cancel(&self) {
        if let Some(read) = self.pending.borrow().as_ref() {
            read.request_cancel();
        }
    }
}

struct WindowView {
    view: Overview,
    live: Option<Live>,
    focus: FocusHandle,
    projects: Vec<FocusHandle>,
    tasks: HashMap<String, FocusHandle>,
    project_scroll: ScrollHandle,
    project_anchors: ListAnchors,
    task_scroll: ScrollHandle,
    detail_scroll: DetailScroll,
    task_anchors: ListAnchors,
}

/// GPUI otherwise reuses the offset of the fixed "details" element across tasks.
#[derive(Default)]
struct DetailScroll {
    root: String,
    task: Option<String>,
    notice: Option<(&'static str, Option<String>)>,
    handle: ScrollHandle,
}

impl DetailScroll {
    fn for_task(&mut self, root: &str, task: Option<&str>, row: Option<&Item>) -> &ScrollHandle {
        // A different diagnostic can appear above the same older evidence.
        // Compare what item_panel shows, ignoring timestamps and raw unknown codes.
        let notice = row.map(|item| {
            (
                status(&item.state),
                item.cause.as_deref().map(cause_message),
            )
        });
        if self.root != root || self.task.as_deref() != task || self.notice != notice {
            self.notice = notice;
            self.root = root.to_owned();
            self.task = task.map(str::to_owned);
            // A late scroll from the previous panel must not move the new one.
            self.handle = ScrollHandle::new();
        }
        &self.handle
    }
}

/// Positions in the rendered list only. The overview and focus handles own identity.
#[derive(Default)]
struct ListAnchors {
    focused: Option<usize>,
    selected: Option<usize>,
}

impl ListAnchors {
    fn reveal_after(&self, previous: Self) -> Option<usize> {
        // Do not undo manual scrolling on unchanged reads or when Tab leaves the list.
        if let Some(index) = self.focused {
            return (self.focused != previous.focused).then_some(index);
        }
        self.selected.filter(|_| self.selected != previous.selected)
    }
}

#[derive(Debug, PartialEq, Eq)]
enum ProjectStep {
    Switch(usize),
    Reveal(usize),
}

fn project_step(
    direction: Navigation,
    current: Option<usize>,
    len: usize,
    active_focused: bool,
) -> Option<ProjectStep> {
    let index = direction.target(current, len)?;
    if Some(index) != current {
        Some(ProjectStep::Switch(index))
    } else {
        // At the boundary, recover only the focused button. Never schedule a read.
        active_focused.then_some(ProjectStep::Reveal(index))
    }
}

enum DetailPage {
    Up,
    Down,
}

impl DetailPage {
    fn target(self, offset: Pixels, height: Pixels, limit: Pixels) -> Pixels {
        // Keep a strip of the previous page visible across long evidence lists.
        let step = height * 0.9;
        match self {
            Self::Up => offset + step,
            Self::Down => offset - step,
        }
        .clamp(-limit, px(0.))
    }
}

enum Shortcut {
    Task(Navigation),
    Details(DetailPage),
    Project(Navigation),
    Refresh,
    CancelRefresh,
}

fn shortcut(key: &str, modifiers: &Modifiers, live: bool, held: bool) -> Option<Shortcut> {
    use Navigation::*;
    let ctrl = Modifiers {
        control: true,
        ..Default::default()
    };
    if *modifiers == Modifiers::default() {
        return match key {
            "up" => Some(Shortcut::Task(Previous)),
            "down" => Some(Shortcut::Task(Next)),
            "home" => Some(Shortcut::Task(First)),
            "end" => Some(Shortcut::Task(Last)),
            "pageup" => Some(Shortcut::Details(DetailPage::Up)),
            "pagedown" => Some(Shortcut::Details(DetailPage::Down)),
            "f5" if live && !held => Some(Shortcut::Refresh),
            "escape" if live && !held => Some(Shortcut::CancelRefresh),
            _ => None,
        };
    }
    if live && !held && *modifiers == ctrl {
        return match key {
            "pageup" => Some(Shortcut::Project(Previous)),
            "pagedown" => Some(Shortcut::Project(Next)),
            _ => None,
        };
    }
    None
}

fn input() -> Result<(Overview, Option<Live>), &'static str> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let (host, root) = match args.as_slice() {
        [mode, python, source, host, first, rest @ ..] if mode == "--live" => {
            let mut roots = vec![first.clone()];
            for root in rest {
                if !roots.contains(root) {
                    roots.push(root.clone());
                }
            }
            if host.is_empty() || roots.iter().any(|root| !Path::new(root).is_absolute()) {
                return Err("Supply the local host name and absolute canonical project roots.");
            }
            let live = Live {
                ledger: Ledger::new(python.into(), source.into())?,
                roots,
                pending: Rc::default(),
            };
            return Ok((
                Overview::new(Project {
                    host: host.clone(),
                    root: first.clone(),
                }),
                Some(live),
            ));
        }
        [host, root] => (host.clone(), root.clone()),
        _ => {
            return Err(
                "Usage: orche-desktop HOST ROOT < overview.json | --live PYTHON ORCHE HOST ROOT [ROOT ...]",
            );
        }
    };
    if host.is_empty() || root.is_empty() || io::stdin().is_terminal() {
        return Err("Supply a host, canonical root and piped overview JSON.");
    }
    let mut view = Overview::new(Project { host, root });
    let request = view.refresh().expect("initial read");
    let (tx, rx) = mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let _ = tx.send(read_snapshot(io::stdin()));
    });
    let bytes = rx
        .recv_timeout(DEADLINE)
        .map_err(|_| "Overview pipe did not finish within 30 seconds.")?
        .map_err(|reason| match reason {
            Failure::InvalidResponse => "Expected a nonempty overview of at most 8 MiB.",
            _ => "Cannot read the overview pipe.",
        })?;
    view.receive(request.finish(Ok(&bytes)));
    match view.latest() {
        Some(Ok(_)) => Ok((view, None)),
        Some(Err(Failure::WrongScope)) => Err("Unexpected overview host, project or source."),
        _ => Err("Invalid project overview. Expected UTF-8 version 1 JSON."),
    }
}

impl WindowView {
    /// Surviving rows retain their handles. Recover only if the removed row still has focus.
    fn recover_focus(&self, removed: HashMap<String, FocusHandle>, window: &Window) {
        if let Some(old) = removed
            .into_values()
            .find(|handle| handle.is_focused(window))
        {
            let page = self.focus.clone();
            window.on_next_frame(move |window, cx| {
                if old.is_focused(window) {
                    window.focus(&page, cx);
                }
            });
        }
    }

    fn switch(&mut self, index: usize, window: &mut Window, cx: &mut Context<Self>) {
        let Some(live) = &self.live else { return };
        let root = live.roots[index].clone();
        if root != self.view.project().root {
            // Let the existing observer settle the old visit before starting the next.
            live.request_cancel();
            self.tasks.clear();
            self.task_scroll = ScrollHandle::new();
            self.task_anchors = ListAnchors::default();
        }
        window.focus(&self.projects[index], cx);
        self.project_anchors = ListAnchors::default();
        let host = self.view.project().host.clone();
        let request = self.view.switch(Project { host, root });
        self.start(request, cx);
    }

    fn refresh(&mut self, cx: &mut Context<Self>) {
        let request = self.view.refresh();
        self.start(request, cx);
    }

    fn key_down(&mut self, event: &KeyDownEvent, window: &mut Window, cx: &mut Context<Self>) {
        let stroke = &event.keystroke;
        match shortcut(
            &stroke.key,
            &stroke.modifiers,
            self.live.is_some(),
            event.is_held,
        ) {
            Some(Shortcut::Refresh) => self.refresh(cx),
            Some(Shortcut::CancelRefresh) => {
                let Some(live) = &self.live else { return };
                if !self.view.cancel_refresh() {
                    return;
                }
                live.request_cancel();
                cx.notify();
            }
            Some(Shortcut::Details(page)) => {
                // Tab can focus another row. Keep the displayed task and keyboard focus.
                if self.view.selected().is_none() {
                    return;
                }
                let scroll = &self.detail_scroll.handle;
                let mut offset = scroll.offset();
                let next =
                    page.target(offset.y, scroll.bounds().size.height, scroll.max_offset().y);
                if next != offset.y {
                    offset.y = next;
                    scroll.set_offset(offset);
                    cx.notify();
                }
            }
            Some(Shortcut::Project(direction)) => {
                let Some(live) = &self.live else { return };
                let current = live
                    .roots
                    .iter()
                    .position(|root| *root == self.view.project().root);
                let active_focused = current.is_some_and(|i| self.projects[i].is_focused(window));
                match project_step(direction, current, live.roots.len(), active_focused) {
                    Some(ProjectStep::Switch(index)) => self.switch(index, window, cx),
                    Some(ProjectStep::Reveal(index)) => {
                        self.project_scroll.scroll_to_item(index);
                        cx.notify();
                    }
                    None => {}
                }
            }
            Some(Shortcut::Task(direction)) => {
                let focused = self
                    .tasks
                    .iter()
                    .find(|(_, focus)| focus.is_focused(window))
                    .map(|(name, _)| name.as_str());
                if self.view.navigate(direction, focused).is_some() {
                    if let Some(handle) = self.view.selected().and_then(|name| self.tasks.get(name))
                    {
                        window.focus(handle, cx);
                    }
                    // An explicit key should reveal even the same row at a list boundary.
                    self.task_anchors = ListAnchors::default();
                    cx.notify();
                }
            }
            None => return,
        }
        cx.stop_propagation();
    }

    fn start(&mut self, request: Option<Request>, cx: &mut Context<Self>) {
        cx.notify();
        let (Some(live), Some(read)) = (&self.live, request) else {
            return;
        };
        live.pending.replace(Some(live.ledger.start(read)));
        // Only one observer runs, including during a coalesced refresh.
        cx.spawn(async move |this, cx| {
            loop {
                cx.background_executor()
                    .timer(Duration::from_millis(40))
                    .await;
                let finished = this.update(cx, |this, cx| {
                    let Some(live) = &this.live else { return true };
                    let mut pending = live.pending.borrow_mut();
                    let Some(task) = pending.as_mut() else {
                        return true;
                    };
                    let Some(reply) = task.poll() else {
                        return false;
                    };
                    *pending = this.view.receive(reply).map(|next| live.ledger.start(next));
                    cx.notify();
                    pending.is_none()
                });
                if !matches!(finished, Ok(false)) {
                    break;
                }
            }
        })
        .detach();
    }
}

fn refresh_notice(view: &Overview) -> Option<&'static str> {
    if view.refresh_queued() {
        Some(if view.refresh_cancelled() {
            "Останавливаю чтение…   ·   Обновление в очереди   ·   Esc — отменить повтор"
        } else {
            "Обновление в очереди   ·   Esc — отменить чтение и повтор"
        })
    } else if view.refresh_cancelled() {
        Some(if view.loading() {
            "Останавливаю чтение…"
        } else {
            "Чтение отменено. Нажмите F5, чтобы повторить."
        })
    } else if view.loading() && !matches!(view.latest(), Some(Ok(_))) {
        Some("Читаю журнал…   ·   Esc — отменить чтение")
    } else {
        None
    }
}

fn failure_message(failure: Failure) -> &'static str {
    match failure {
        Failure::Timeout => "Истекло время чтения журнала.",
        Failure::Unavailable => "Не удалось прочитать журнал.",
        Failure::WrongScope => "Ответ относится к другому проекту, компьютеру или источнику.",
        Failure::InvalidResponse => "Получен некорректный снимок.",
    }
}

fn status(state: &State) -> &'static str {
    match state {
        State::Complete => "Журнал прочитан",
        State::Empty => "Нет событий",
        State::Missing => "Источник отсутствует",
        State::Incomplete => "Неполные данные",
        State::Stale => "Источник изменился во время чтения",
    }
}

/// Keep recognized ledger codes for comparison with the CLI. An unfamiliar
/// cause is not free-form text to render from a piped snapshot.
fn cause_message(code: &str) -> String {
    let reason = match code {
        "active-directory-missing" => "Папка активных задач не найдена.",
        "active-directory-changed" => "Список задач изменился во время чтения.",
        "unqualified-active-directory" => "Не удалось подтвердить папку активных задач.",
        "one-or-more-items-unavailable" => "Часть журналов недоступна или не прошла проверку.",
        "one-or-more-items-changed" => "Данные некоторых журналов изменились во время чтения.",
        "item-missing" => "Папка задачи не найдена.",
        "unqualified-item-directory" => "Не удалось подтвердить папку задачи.",
        "journal-missing" => "В папке задачи нет журнала.",
        "unqualified-journal-file" => "Не удалось подтвердить файл журнала.",
        "source-changed" => "Файл журнала изменился во время чтения.",
        "source-read-failed" => "Не удалось прочитать источник. Проверьте доступ.",
        "journal-not-fully-validated" => "Журнал или данные задачи не прошли проверку.",
        _ => return "Неизвестная причина. Проверьте исходный снимок.".into(),
    };
    format!("{reason} ({code})")
}

fn count(value: Option<u64>) -> String {
    value.map_or_else(|| "неизвестно".into(), |n| n.to_string())
}

fn caption(text: impl Into<SharedString>) -> Div {
    div()
        .text_size(px(13.))
        .text_color(rgb(0x58687f))
        .child(text.into())
}

fn item_panel(row: &Item, stale: bool) -> Div {
    let mut panel = div().flex().flex_col().gap_3().child(
        div()
            .text_size(px(20.))
            .font_weight(FontWeight::SEMIBOLD)
            .child(row.work_item.clone()),
    );
    if stale {
        panel = panel.child("Последний полный снимок задачи   ·   Данные устарели");
    } else {
        panel = panel.child(status(&row.state));
    }
    panel = panel.child(caption(format!("{}   ·   {}", row.observed_at, row.source)));
    if let Some(cause) = &row.cause {
        panel = panel.child(caption(cause_message(cause)));
    }
    if row.total_runs.is_none() {
        return panel.child("Число событий и материалы проверки неизвестны.");
    }
    panel = panel.child(format!(
        "Событий — {}     С подтверждением — {}",
        count(row.total_runs),
        count(row.with_evidence)
    ));
    if row.evidence_links.is_empty() {
        return panel.child("В снимке нет ссылок на материалы");
    }
    panel
        .child(caption(if stale {
            "Материалы проверки из прошлого снимка"
        } else {
            "Материалы проверки"
        }))
        .children(row.evidence_links.iter().cloned())
}

impl Render for WindowView {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let project = self.view.project();
        let selected = self.view.selected();
        let mut header = div()
            .flex()
            .flex_col()
            .p_4()
            .gap_1()
            .child(
                div()
                    .text_size(px(20.))
                    .font_weight(FontWeight::SEMIBOLD)
                    .text_color(rgb(0x2459b9))
                    .child("Orche   /   Обзор проекта"),
            )
            .child(format!("{}   ·   {}", project.host, project.root));
        if let Some(live) = &self.live {
            let mut actions = div()
                .id("project-actions")
                .flex()
                .gap_2()
                .track_scroll(&self.project_scroll)
                .overflow_x_scroll();
            let previous = std::mem::take(&mut self.project_anchors);
            for (index, root) in live.roots.iter().enumerate() {
                let active = *root == project.root;
                if self.projects[index].is_focused(window) {
                    self.project_anchors.focused = Some(index);
                }
                if active {
                    self.project_anchors.selected = Some(index);
                }
                let button = Button::new(format!("project-{index}"))
                    .label(root.clone())
                    .aria_selected(active)
                    .track_focus(&self.projects[index])
                    .tab_stop(true)
                    .on_click(cx.listener(move |this, _, window, cx| {
                        this.switch(index, window, cx);
                    }));
                actions = actions.child(if active { button.primary() } else { button });
            }
            if let Some(index) = self.project_anchors.reveal_after(previous) {
                self.project_scroll.scroll_to_item(index);
            }
            let refresh = Button::new("refresh")
                .label("Обновить  F5")
                .tab_stop(true)
                .on_click(cx.listener(|this, _, _, cx| this.refresh(cx)));
            header = header.child(div().flex().gap_2().child(refresh).child(actions));
            if live.roots.len() > 1 {
                header = header.child(caption("Ctrl+PageUp / PageDown   ·   Сменить проект"));
            }
        }
        let notice = refresh_notice(&self.view);
        if let Some(message) = notice {
            header = header.child(caption(message));
        }
        if let Some(old) = self.view.stale() {
            header = header.child(caption(format!(
                "Последний полный снимок   ·   {}   ·   Событий — {}   ·   Данные устарели",
                old.observed_at,
                count(old.total_runs)
            )));
        }
        let page = div()
            .id("overview")
            .track_focus(&self.focus)
            .on_key_down(cx.listener(Self::key_down))
            .size_full()
            .flex()
            .flex_col()
            .bg(rgb(0xffffff))
            .text_color(rgb(0x172235))
            .text_size(px(15.));
        let mut previous = std::mem::take(&mut self.tasks);
        let selection = self.view.selection();
        let scroll = self
            .detail_scroll
            .for_task(&project.root, selected, selection.current);
        let mut detail = div()
            .id("details")
            .track_scroll(scroll)
            .flex_1()
            .min_w_0()
            .min_h_0()
            .flex()
            .flex_col()
            .gap_3()
            .p_5()
            .overflow_y_scroll();
        if let Some(row) = selection.current {
            detail = detail.child(item_panel(row, false));
        } else if let Some(name) = selected {
            detail = detail.child(format!("Нет актуальных данных для задачи «{name}»."));
        }
        if let Some(row) = selection.stale {
            detail = detail.child(item_panel(row, true));
        }
        let previous_anchors = std::mem::take(&mut self.task_anchors);
        let data = match self.view.latest() {
            Some(Ok(data)) => data,
            Some(Err(reason)) => {
                self.recover_focus(previous, window);
                header = header.child(failure_message(reason));
                if notice.is_none() {
                    header = header.child(caption("Проверьте источник и нажмите «Обновить»."));
                }
                return page.child(header).child(detail);
            }
            None => return page.child(header),
        };
        let mode = if self.view.loading() && notice.is_none() {
            "Обновляю снимок…   ·   Esc — отменить чтение"
        } else {
            "Снимок"
        };
        header = header.child(caption(format!(
            "{mode}   ·   {}   ·   Только чтение",
            data.observed_at
        )));
        let mut list = div()
            .id("tasks")
            .flex()
            .flex_col()
            .gap_2()
            .p_4()
            .w(px(288.))
            .bg(rgb(0xf5f7fb))
            .track_scroll(&self.task_scroll)
            .overflow_y_scroll()
            .child(caption(
                "Задачи   ·   ↑ ↓   Home / End\nСведения   ·   PageUp / PageDown",
            ));
        self.tasks.reserve(data.items.len());
        for (index, row) in data.items.iter().enumerate() {
            let name = row.work_item.clone();
            let picked = selected == Some(name.as_str());
            let (key, handle) = previous
                .remove_entry(&name)
                .unwrap_or_else(|| (name.clone(), cx.focus_handle()));
            if handle.is_focused(window) {
                self.task_anchors.focused = Some(index);
            }
            if picked {
                self.task_anchors.selected = Some(index);
            }
            self.tasks.insert(key, handle.clone());
            let button = Button::new(name.clone())
                .label(name.clone())
                .aria_selected(picked)
                .track_focus(&handle)
                .tab_stop(true)
                .on_click(cx.listener(move |this, _, window, cx| {
                    if this.view.select(&name) {
                        window.focus(&handle, cx);
                        cx.notify();
                    }
                }));
            list = list.child(if picked { button.primary() } else { button });
        }
        if let Some(index) = self.task_anchors.reveal_after(previous_anchors) {
            // The caption precedes the rows. GPUI resolves this request at prepaint.
            self.task_scroll.scroll_to_item(index + 1);
        }
        self.recover_focus(previous, window);

        if selected.is_none() && data.items.is_empty() {
            detail = detail.child(if data.item_count == Some(0) {
                "В проекте нет активных задач."
            } else {
                "Не удалось получить список задач. Проверьте источник и создайте новый снимок."
            });
        } else if selected.is_none() {
            detail = detail.child("Выберите задачу слева, чтобы посмотреть её журнал.");
        }

        page.child(header)
            .child(
                div()
                    .flex()
                    .flex_1()
                    .min_h_0()
                    .border_y_1()
                    .border_color(rgb(0xdce3ee))
                    .child(list)
                    .child(detail),
            )
            .child(
                div()
                    .p_3()
                    .child(format!(
                        "{}   ·   {}   ·   Всего событий — {}",
                        data.source,
                        status(&data.state),
                        count(data.total_runs)
                    ))
                    .children(
                        data.cause
                            .as_deref()
                            .map(|code| caption(cause_message(code))),
                    ),
            )
    }
}

fn main() -> std::process::ExitCode {
    let (view, live) = match input() {
        Ok(view) => view,
        Err(message) => {
            eprintln!("{message}");
            return std::process::ExitCode::FAILURE;
        }
    };
    let opened = Rc::new(Cell::new(false));
    let window_opened = opened.clone();
    gpui_kit::application()
        .with_assets(gpui_kit::assets::Assets)
        .run(move |cx| {
            gpui_kit::init(cx);
            let pending = live.as_ref().map(|live| live.pending.clone());
            cx.on_window_closed(move |cx, _| {
                if let Some(task) = &pending {
                    task.take();
                }
                cx.quit();
            })
            .detach();
            let window = gpui_kit::open_window(WindowOptions::default(), cx, move |window, cx| {
                cx.new(move |cx| {
                    let focus = cx.focus_handle();
                    window.focus(&focus, cx);
                    let mut view = WindowView {
                        view,
                        projects: (0..live.as_ref().map_or(0, |l| l.roots.len()))
                            .map(|_| cx.focus_handle())
                            .collect(),
                        live,
                        focus,
                        tasks: HashMap::new(),
                        project_scroll: ScrollHandle::new(),
                        project_anchors: ListAnchors::default(),
                        task_scroll: ScrollHandle::new(),
                        detail_scroll: DetailScroll::default(),
                        task_anchors: ListAnchors::default(),
                    };
                    if view.live.is_some() {
                        view.refresh(cx);
                    }
                    view
                })
            });
            cx.spawn(async move |cx| match window.await {
                Ok(_) => window_opened.set(true),
                Err(_) => {
                    eprintln!("Cannot open the project overview window.");
                    let _ = cx.update(|cx| cx.quit());
                }
            })
            .detach();
        });
    if opened.get() {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::FAILURE
    }
}

#[cfg(test)]
mod tests {
    use super::{ListAnchors, Modifiers, Navigation, Shortcut, cause_message, shortcut};

    #[test]
    fn show_and_withdraw_a_retry_while_the_previous_read_stops() {
        use super::{Failure, Overview, Project, refresh_notice};

        let sample = include_bytes!("../../../tests/fixtures/agent-run-ledger/overview-v1.json");
        let project = |root: &str| Project {
            host: "fixture-host".into(),
            root: root.into(),
        };
        let root = "/fixture/project";
        let mut view = Overview::new(project(root));
        let first = view.refresh().unwrap();
        assert!(view.receive(first.finish(Err(Failure::Timeout))).is_none());
        let old = view.refresh().unwrap();
        assert!(view.refresh().is_none());
        assert!(refresh_notice(&view).unwrap().contains("в очереди"));
        assert!(view.cancel_refresh());
        let stopping = refresh_notice(&view).unwrap();
        assert!(view.refresh().is_none());
        let queued = refresh_notice(&view).unwrap();
        assert!(queued.contains("в очереди") && queued.contains("Esc"));
        assert_ne!(queued, stopping);
        assert!(view.cancel_refresh());
        assert_eq!(refresh_notice(&view), Some(stopping));
        assert!(matches!(view.latest(), Some(Err(Failure::Timeout))));

        // A switch queues the latest visit again, including a return to the same root.
        assert!(view.switch(project("/b")).is_none());
        assert_eq!(refresh_notice(&view), Some(queued));
        assert!(view.switch(project(root)).is_none());
        assert_eq!(refresh_notice(&view), Some(queued));
        let retry = view.receive(old.finish(Err(Failure::Unavailable))).unwrap();
        assert_eq!(retry.project(), &project(root));
        assert!(view.latest().is_none());
        assert_ne!(refresh_notice(&view), Some(queued));
        assert!(view.receive(retry.finish(Ok(sample))).is_none());
        assert!(view.select("ledger-helper"));
        assert_eq!(refresh_notice(&view), None);
    }

    #[test]
    fn explain_missing_and_unverified_sources_without_relaying_arbitrary_input() {
        let missing = cause_message("journal-missing");
        let invalid = cause_message("journal-not-fully-validated");
        assert!(missing.contains("нет журнала") && missing.contains("journal-missing"));
        assert!(
            invalid.contains("не прошли проверку")
                && invalid.contains("journal-not-fully-validated")
        );
        assert!(!cause_message("unknown\nprivate text").contains("private text"));
    }

    #[test]
    fn reveal_moved_focus_before_selection_without_replaying_scroll() {
        let mut previous = ListAnchors::default();
        let mut render = |focused, selected| {
            let old = std::mem::replace(&mut previous, ListAnchors { focused, selected });
            previous.reveal_after(old)
        };
        // Project buttons start at index zero. Tab may leave the active project unchanged.
        assert_eq!(render(None, Some(0)), Some(0));
        assert_eq!(render(Some(6), Some(0)), Some(6));
        assert_eq!(render(Some(6), Some(0)), None);
        assert_eq!(render(None, Some(0)), None);
        assert_eq!(render(Some(0), Some(0)), Some(0));
        assert_eq!(render(None, Some(80)), Some(80));
        assert_eq!(render(None, Some(80)), None);
        assert_eq!(render(Some(9), Some(80)), Some(9));
        assert_eq!(render(Some(9), Some(1)), None);
        assert_eq!(render(Some(90), Some(2)), Some(90));
        assert_eq!(render(None, Some(2)), None);
        assert_eq!(render(None, Some(42)), Some(42));
        assert_eq!(render(None, None), None);
        assert_eq!(render(None, Some(42)), Some(42));
    }

    #[test]
    fn detail_scroll_survives_refresh_but_never_follows_a_different_task() {
        use super::{DetailScroll, px};

        let mut panel = DetailScroll::default();
        let first = panel.for_task("project-a", Some("one"), None).clone();
        let top = first.offset();
        let mut below = top;
        below.y = px(-80.);
        first.set_offset(below);
        assert_eq!(
            panel.for_task("project-a", Some("one"), None).offset(),
            below
        );

        let second = panel.for_task("project-a", Some("two"), None).clone();
        assert_eq!(second.offset(), top);
        second.set_offset(below);
        first.set_offset(top);
        assert_eq!(second.offset(), below);

        let other = panel.for_task("project-b", Some("two"), None).clone();
        assert_eq!(other.offset(), top);
        other.set_offset(below);
        assert_eq!(panel.for_task("project-b", None, None).offset(), top);
        assert_eq!(panel.for_task("project-b", Some("two"), None).offset(), top);
    }

    #[test]
    fn reveal_failure_and_recovery_once_with_or_without_older_evidence() {
        use super::{DetailScroll, Failure, Overview, Project, px};
        use serde_json::{Value, json};

        let sample = include_bytes!("../../../tests/fixtures/agent-run-ledger/overview-v1.json");
        for has_previous in [true, false] {
            let mut view = Overview::new(Project {
                host: "fixture-host".into(),
                root: "/fixture/project".into(),
            });
            let mut data: Value = serde_json::from_slice(sample).unwrap();
            let paths: Vec<_> = (0..80).map(|n| format!("reviews/{n}.md")).collect();
            data["items"][0]["evidenceLinks"] = json!(paths);
            data["items"][0]["totalRuns"] = json!(80);
            data["totalRuns"] = json!(80);
            if !has_previous {
                data["state"] = json!("incomplete");
                data["totalRuns"] = Value::Null;
                data["withEvidence"] = Value::Null;
                data["itemCount"] = Value::Null;
            }
            let bytes = serde_json::to_vec(&data).unwrap();
            let read = view.refresh().unwrap();
            assert!(view.receive(read.finish(Ok(&bytes))).is_none());
            assert!(view.select("ledger-helper"));
            let mut panel = DetailScroll::default();
            let mut refresh = |result: Result<&[u8], Failure>| {
                let read = view.refresh().unwrap();
                assert!(view.receive(read.finish(result)).is_none());
                assert_eq!(view.selected(), Some("ledger-helper"));
                let selection = view.selection();
                assert_eq!(selection.stale.is_some(), result.is_err() && has_previous);
                panel
                    .for_task(&view.project().root, view.selected(), selection.current)
                    .clone()
            };
            let current = refresh(Ok(&bytes));
            let top = current.offset();
            let mut below = top;
            below.y = px(-720.);
            current.set_offset(below);
            for _ in 0..3 {
                assert_eq!(refresh(Ok(&bytes)).offset(), below);
            }
            let failed = refresh(Err(Failure::Unavailable));
            assert_eq!(failed.offset(), top);
            failed.set_offset(below);
            assert_eq!(refresh(Err(Failure::Unavailable)).offset(), below);
            let recovered = refresh(Ok(&bytes));
            assert_eq!(recovered.offset(), top);
            failed.set_offset(top);
            failed.set_offset(below);
            assert_eq!(recovered.offset(), top);

            if has_previous {
                // Two reads can fail for different reasons while showing
                // exactly the same long list of older evidence.
                data["state"] = json!("incomplete");
                data["cause"] = json!("one-or-more-items-unavailable");
                data["totalRuns"] = Value::Null;
                data["withEvidence"] = Value::Null;
                data["items"][0]["state"] = json!("incomplete");
                data["items"][0]["totalRuns"] = Value::Null;
                data["items"][0]["withEvidence"] = Value::Null;
                data["items"][0]["evidenceLinks"] = json!([]);
                let mut problem = |cause: &str, second: u8| {
                    data["items"][0]["cause"] = json!(cause);
                    data["items"][0]["observedAt"] =
                        json!(format!("2026-12-27T10:00:{second:02}Z"));
                    let bytes = serde_json::to_vec(&data).unwrap();
                    let read = view.refresh().unwrap();
                    assert!(view.receive(read.finish(Ok(&bytes))).is_none());
                    let selection = view.selection();
                    assert_eq!(selection.stale.unwrap().evidence_links.len(), paths.len());
                    panel
                        .for_task(&view.project().root, view.selected(), selection.current)
                        .clone()
                };
                problem("source-read-failed", 2).set_offset(below);
                assert_eq!(problem("source-read-failed", 3).offset(), below);
                assert_eq!(problem("journal-not-fully-validated", 4).offset(), top);
            }
        }
    }

    #[test]
    fn project_boundary_recovers_manual_scroll_only_for_the_focused_button() {
        use super::{Navigation::*, ProjectStep::*, project_step};

        for (direction, end) in [(Previous, 0), (Next, 79)] {
            assert_eq!(
                project_step(direction, Some(end), 80, true),
                Some(Reveal(end))
            );
            assert_eq!(project_step(direction, Some(end), 80, false), None);
        }
        assert_eq!(project_step(Next, Some(78), 80, false), Some(Switch(79)));
    }

    #[test]
    fn page_keys_scroll_details_in_both_modes_with_overlap_and_bounded_offsets() {
        use super::px;

        for live in [false, true] {
            let page = |key, held, offset| {
                let Some(Shortcut::Details(direction)) =
                    shortcut(key, &Modifiers::default(), live, held)
                else {
                    panic!("expected detail navigation");
                };
                direction.target(offset, px(100.), px(125.))
            };
            let first = page("pagedown", false, px(0.));
            assert!(first < px(0.) && first > px(-100.));
            let last = page("pagedown", true, first);
            assert_eq!(last, px(-125.));
            assert_eq!(page("pagedown", true, last), last);
            assert_eq!(page("pageup", false, first), px(0.));
            assert_eq!(page("pageup", true, px(0.)), px(0.));
        }
    }

    #[test]
    fn only_explicit_live_shortcuts_may_start_reads() {
        let plain = Modifiers::default();
        let ctrl = Modifiers {
            control: true,
            ..Default::default()
        };
        let extra = Modifiers {
            control: true,
            shift: true,
            ..Default::default()
        };
        assert!(matches!(
            shortcut("f5", &plain, true, false),
            Some(Shortcut::Refresh)
        ));
        assert!(matches!(
            shortcut("pageup", &ctrl, true, false),
            Some(Shortcut::Project(Navigation::Previous))
        ));
        assert!(matches!(
            shortcut("pagedown", &ctrl, true, false),
            Some(Shortcut::Project(Navigation::Next))
        ));
        assert!(matches!(
            shortcut("escape", &plain, true, false),
            Some(Shortcut::CancelRefresh)
        ));
        for (key, modifiers) in [
            ("f5", &plain),
            ("escape", &plain),
            ("pageup", &ctrl),
            ("pagedown", &ctrl),
        ] {
            assert!(shortcut(key, modifiers, false, false).is_none());
            assert!(shortcut(key, modifiers, true, true).is_none());
            assert!(shortcut(key, &extra, true, false).is_none());
        }
        assert!(matches!(
            shortcut("down", &plain, false, true),
            Some(Shortcut::Task(Navigation::Next))
        ));
        assert!(shortcut("tab", &plain, true, false).is_none());
    }
}
