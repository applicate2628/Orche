//! Display one bounded UTF-8 snapshot from the existing overview command.
//! No shell, provider, filesystem or live worker access is required.

use gpui_kit::{component::button::*, *};
use orche_desktop::{Failure, Overview, Project, State};
use std::cell::Cell;
use std::io::{self, IsTerminal, Read};
use std::rc::Rc;
use std::sync::mpsc;
use std::time::Duration;

// Limit the single-shot preview's memory and wait for a closed pipe. Exceeding
// either budget rejects this preview, never a project or its ledger.
const MAX_BYTES: u64 = 8 * 1024 * 1024;

fn input() -> Result<Overview, &'static str> {
    let mut args = std::env::args().skip(1);
    let (Some(host), Some(root), None) = (args.next(), args.next(), args.next()) else {
        return Err("Usage: orche-desktop HOST CANONICAL_ROOT < overview.json");
    };
    if host.is_empty() || root.is_empty() || io::stdin().is_terminal() {
        return Err("Supply a host, canonical root and piped overview JSON.");
    }
    let mut view = Overview::new(Project { host, root });
    let request = view.refresh().expect("initial read");
    let (tx, rx) = mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let read = io::stdin().take(MAX_BYTES + 1).read_to_end(&mut bytes);
        let _ = tx.send(read.map(|_| bytes));
    });
    let bytes = rx
        .recv_timeout(Duration::from_secs(30))
        .map_err(|_| "Overview pipe did not finish within 30 seconds.")?
        .map_err(|_| "Cannot read the overview pipe.")?;
    if bytes.is_empty() || bytes.len() as u64 > MAX_BYTES {
        return Err("Expected a nonempty overview of at most 8 MiB.");
    }
    view.receive(request.finish(Ok(&bytes)));
    match view.latest() {
        Some(Ok(_)) => Ok(view),
        Some(Err(Failure::WrongScope)) => Err("Unexpected overview host, project or source."),
        _ => Err("Invalid project overview. Expected UTF-8 version 1 JSON."),
    }
}

struct WindowView(Overview);

fn status(state: &State) -> &'static str {
    match state {
        State::Complete => "Журнал прочитан",
        State::Empty => "Нет событий",
        State::Missing => "Источник отсутствует",
        State::Incomplete => "Неполные данные",
        State::Stale => "Источник изменился во время чтения",
    }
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

impl Render for WindowView {
    fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let data = self
            .0
            .latest()
            .expect("initial read")
            .expect("validated overview");
        let project = self.0.project();
        let selected = self.0.selected();
        let mut list = div()
            .id("tasks")
            .flex()
            .flex_col()
            .gap_2()
            .p_4()
            .w(px(288.))
            .bg(rgb(0xf5f7fb))
            .overflow_y_scroll()
            .child(caption("Задачи проекта"));
        for row in &data.items {
            let name = row.work_item.clone();
            let picked = selected == Some(name.as_str());
            let button = Button::new(name.clone())
                .label(name.clone())
                .aria_selected(picked)
                .tab_stop(true)
                .on_click(cx.listener(move |this, _, _, cx| {
                    if this.0.select(&name) {
                        cx.notify();
                    }
                }));
            list = list.child(if picked { button.primary() } else { button });
        }

        let mut detail = div()
            .id("details")
            .flex_1()
            .min_w_0()
            .flex()
            .flex_col()
            .gap_3()
            .p_5()
            .overflow_y_scroll();
        if let Some(row) = data
            .items
            .iter()
            .find(|item| selected == Some(item.work_item.as_str()))
        {
            detail = detail
                .child(
                    div()
                        .text_size(px(20.))
                        .font_weight(FontWeight::SEMIBOLD)
                        .child(row.work_item.clone()),
                )
                .child(status(&row.state))
                .child(caption(format!("{}   ·   {}", row.observed_at, row.source)))
                .child(format!(
                    "Событий — {}     С подтверждением — {}",
                    count(row.total_runs),
                    count(row.with_evidence)
                ))
                .child(caption("Материалы проверки"));
            if row.evidence_links.is_empty() {
                detail = detail.child("В снимке нет ссылок на материалы");
            }
            for link in &row.evidence_links {
                detail = detail.child(link.clone());
            }
            if let Some(cause) = &row.cause {
                detail = detail.child(caption(cause.clone()));
            }
        } else if !data.items.is_empty() {
            detail = detail.child("Выберите задачу слева, чтобы посмотреть её журнал.");
        } else {
            detail = detail.child(if data.item_count == Some(0) {
                "В проекте нет активных задач."
            } else {
                "Не удалось получить список задач. Проверьте источник и создайте новый снимок."
            });
        }

        div()
            .size_full()
            .flex()
            .flex_col()
            .bg(rgb(0xffffff))
            .text_color(rgb(0x172235))
            .text_size(px(15.))
            .child(
                div()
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
                    .child(format!("{}   ·   {}", project.host, project.root))
                    .child(caption(format!(
                        "Снимок   ·   {}   ·   Только чтение",
                        data.observed_at
                    ))),
            )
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
                    .children(data.cause.clone().map(caption)),
            )
    }
}

fn main() -> std::process::ExitCode {
    let view = match input() {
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
            cx.on_window_closed(|cx, _| cx.quit()).detach();
            let window = gpui_kit::open_window(WindowOptions::default(), cx, move |_, cx| {
                cx.new(|_| WindowView(view))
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
