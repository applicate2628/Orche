//! Inspect a piped snapshot or explicitly selected local projects.

use gpui_kit::{component::button::*, *};
use orche_desktop::live::{DEADLINE, Ledger, Pending, read_snapshot};
use orche_desktop::{Failure, Overview, Project, Read as Request, State};
use std::cell::{Cell, RefCell};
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

struct WindowView {
    view: Overview,
    live: Option<Live>,
}

fn input() -> Result<WindowView, &'static str> {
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
            return Ok(WindowView {
                view: Overview::new(Project {
                    host: host.clone(),
                    root: first.clone(),
                }),
                live: Some(live),
            });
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
        Some(Ok(_)) => Ok(WindowView { view, live: None }),
        Some(Err(Failure::WrongScope)) => Err("Unexpected overview host, project or source."),
        _ => Err("Invalid project overview. Expected UTF-8 version 1 JSON."),
    }
}

impl WindowView {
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
                .overflow_x_scroll();
            for (index, root) in live.roots.iter().enumerate() {
                let active = *root == project.root;
                let target = root.clone();
                let button = Button::new(format!("project-{index}"))
                    .label(root.clone())
                    .aria_selected(active)
                    .tab_stop(true)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        let host = this.view.project().host.clone();
                        let request = this.view.switch(Project {
                            host,
                            root: target.clone(),
                        });
                        this.start(request, cx);
                    }));
                actions = actions.child(if active { button.primary() } else { button });
            }
            let refresh = Button::new("refresh")
                .label("Обновить")
                .tab_stop(true)
                .on_click(cx.listener(|this, _, _, cx| {
                    let request = this.view.refresh();
                    this.start(request, cx);
                }));
            header = header.child(div().flex().gap_2().child(refresh).child(actions));
        }
        if self.view.loading() && !matches!(self.view.latest(), Some(Ok(_))) {
            header = header.child(caption("Читаю журнал…"));
        }
        if let Some(old) = self.view.stale() {
            header = header.child(caption(format!(
                "Последний полный снимок   ·   {}   ·   Событий — {}   ·   Данные устарели",
                old.observed_at,
                count(old.total_runs)
            )));
        }
        let page = div()
            .size_full()
            .flex()
            .flex_col()
            .bg(rgb(0xffffff))
            .text_color(rgb(0x172235))
            .text_size(px(15.));
        let data = match self.view.latest() {
            Some(Ok(data)) => data,
            Some(Err(reason)) => {
                return page.child(
                    header
                        .child(failure_message(reason))
                        .child(caption("Проверьте источник и нажмите «Обновить».")),
                );
            }
            None => return page.child(header),
        };
        let mode = if self.view.loading() {
            "Обновляю снимок…"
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
                    if this.view.select(&name) {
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
                    .children(data.cause.clone().map(caption)),
            )
    }
}

fn main() -> std::process::ExitCode {
    let mut view = match input() {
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
            let pending = view.live.as_ref().map(|live| live.pending.clone());
            cx.on_window_closed(move |cx, _| {
                if let Some(task) = &pending {
                    task.take();
                }
                cx.quit();
            })
            .detach();
            let window = gpui_kit::open_window(WindowOptions::default(), cx, move |_, cx| {
                cx.new(move |cx| {
                    if view.live.is_some() {
                        let initial = view.view.refresh();
                        view.start(initial, cx);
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
