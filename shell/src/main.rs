// Agribank Assistant, branch edition: starts the bundled services and shows the app in a window.
//
// runtime/ (installed next to the exe):
//   python/   Python with the backend's packages        app/   backend code (app.main, app.worker)
//   pgsql/    PostgreSQL + pgvector binaries             web/   frontend (static export)
// Data (pgdata/, files/, logs/, secret) in <install folder>\data, so it lives on the drive chosen
// at install time; %LOCALAPPDATA%\vn.agribank.assistant if the install folder is read-only.
// The Docling add-on, a separate installer (python/, models/, server.py; folder in the registry at
// HKCU\Software\Agribank\Docling InstallDir), is started too when present; without it the
// address in Settings is used.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, File, OpenOptions};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use rand::distr::{Alphanumeric, SampleString};
use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

struct Services {
    children: Vec<Child>,
    pg_ctl: PathBuf,
    pgdata: PathBuf,
    #[cfg(windows)]
    _job: job::Job,
}

impl Services {
    fn stop(&mut self) {
        for c in &mut self.children {
            let _ = c.kill();
            let _ = c.wait();
        }
        self.children.clear();
        let _ = hidden(&self.pg_ctl)
            .args(["stop", "-m", "fast", "-w", "-D"])
            .arg(&self.pgdata)
            .status();
    }
}

#[derive(Default)]
struct State(Mutex<Option<Services>>);

/// The folder, created if needed, when this user can write there.
fn writable(dir: &Path) -> Option<PathBuf> {
    fs::create_dir_all(dir).ok()?;
    let probe = dir.join(".write-test");
    fs::write(&probe, b"").ok()?;
    let _ = fs::remove_file(&probe);
    Some(dir.to_path_buf())
}

/// Where the Docling add-on's installer put it.
#[cfg(windows)]
fn addon_dir() -> Option<PathBuf> {
    let key = winreg::RegKey::predef(winreg::enums::HKEY_CURRENT_USER)
        .open_subkey("Software\\Agribank\\Docling")
        .ok()?;
    let dir: String = key.get_value("InstallDir").ok()?;
    Some(PathBuf::from(dir))
}

#[cfg(not(windows))]
fn addon_dir() -> Option<PathBuf> {
    None
}

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind("127.0.0.1:0")?.local_addr()?.port())
}

/// A command without a console window, and without our stdin/stdout: pg_ctl leaves the server
/// running, and the server would otherwise hold them open.
fn hidden(program: &Path) -> Command {
    let mut cmd = Command::new(program);
    cmd.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

fn log_file(dir: &Path, name: &str) -> std::io::Result<File> {
    OpenOptions::new().create(true).append(true).open(dir.join(name))
}

fn check(status: std::io::Result<std::process::ExitStatus>, what: &str) -> Result<(), String> {
    match status {
        Ok(s) if s.success() => Ok(()),
        Ok(s) => Err(format!("{what} thất bại (mã {s}). Xem thư mục logs.")),
        Err(e) => Err(format!("Không chạy được {what}: {e}")),
    }
}

/// The database password: made on first run, kept in the user's own data folder.
fn secret(data: &Path) -> std::io::Result<String> {
    let path = data.join("secret");
    if let Ok(s) = fs::read_to_string(&path) {
        return Ok(s.trim().to_string());
    }
    let s = Alphanumeric.sample_string(&mut rand::rng(), 32);
    fs::write(&path, &s)?;
    Ok(s)
}

/// For map_err: an I/O error with what was being done.
fn e(what: &str) -> impl FnOnce(std::io::Error) -> String + '_ {
    move |err| format!("{what}: {err}")
}

fn start(runtime: &Path, data: &Path, addon: &Path) -> Result<(Services, String), String> {
    let logs = data.join("logs");
    fs::create_dir_all(&logs).map_err(e("Không tạo được thư mục logs"))?;
    let pgbin = runtime.join("pgsql").join("bin");
    let pg_ctl = pgbin.join("pg_ctl.exe");
    let pgdata = data.join("pgdata");
    let password = secret(data).map_err(e("Không tạo được mật khẩu CSDL"))?;
    #[cfg(windows)]
    let job = job::Job::new().map_err(e("Không tạo được job object"))?;

    // --- PostgreSQL (pg_ctl: postgres refuses to run directly as an administrator) ---
    if !pgdata.join("PG_VERSION").exists() {
        let pwfile = data.join("pwfile");
        fs::write(&pwfile, &password).map_err(e("pwfile"))?;
        let status = hidden(&pgbin.join("initdb.exe"))
            .arg("-D")
            .arg(&pgdata)
            .args(["-U", "agribank", "-E", "UTF8", "--locale=C", "--auth=scram-sha-256"])
            .arg(format!("--pwfile={}", pwfile.display()))
            .stdout(log_file(&logs, "initdb.log").map_err(e("log"))?)
            .stderr(log_file(&logs, "initdb.log").map_err(e("log"))?)
            .status();
        let _ = fs::remove_file(&pwfile);
        check(status, "Khởi tạo CSDL")?;
    }
    // A previous run that did not shut down cleanly may have left it running.
    let _ = hidden(&pg_ctl).args(["stop", "-m", "fast", "-w", "-D"]).arg(&pgdata).status();
    let pg_port = free_port().map_err(e("Không tìm được cổng trống"))?;
    check(
        hidden(&pg_ctl)
            .args(["start", "-w", "-t", "60", "-D"])
            .arg(&pgdata)
            .arg("-l")
            .arg(logs.join("postgres.log"))
            .arg("-o")
            .arg(format!("-p {pg_port} -c listen_addresses=127.0.0.1"))
            .status(),
        "Khởi động CSDL",
    )?;

    // --- Docling add-on (optional) ---
    let mut children = Vec::new();
    let mut docling_url = String::new();
    let addon_python = addon.join("python").join("python.exe");
    if addon_python.exists() && addon.join("server.py").exists() {
        let port = free_port().map_err(e("Không tìm được cổng trống"))?;
        let out = log_file(&logs, "docling.log").map_err(e("log"))?;
        let err = out.try_clone().map_err(e("log"))?;
        let child = hidden(&addon_python)
            .current_dir(addon)
            .args(["server.py", "--port", &port.to_string()])
            .env("DOCLING_ARTIFACTS_PATH", addon.join("models").join("docling"))
            .env("HF_HUB_OFFLINE", "1")
            .env("PYTHONUTF8", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .stdout(out)
            .stderr(err)
            .spawn()
            .map_err(e("Không chạy được Agribank Docling"))?;
        #[cfg(windows)]
        job.add(&child);
        children.push(child);
        docling_url = format!("http://127.0.0.1:{port}");
    }

    // --- API and worker ---
    let python = runtime.join("python").join("python.exe");
    let api_port = free_port().map_err(e("Không tìm được cổng trống"))?;
    let token = Alphanumeric.sample_string(&mut rand::rng(), 40);
    let db = format!("postgresql+asyncpg://agribank:{password}@127.0.0.1:{pg_port}/postgres");
    let env = |cmd: &mut Command| {
        cmd.current_dir(runtime)
            .env("DATABASE_URL", &db)
            .env("DATA_DIR", data.join("files"))
            .env("APP_TOKEN", &token)
            .env("STATIC_DIR", runtime.join("web"))
            .env("APP_VERSION", env!("CARGO_PKG_VERSION"))
            .env("DOCLING_URL", &docling_url)
            .env("PYTHONUTF8", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .stdin(Stdio::null());
    };
    for (name, args) in [
        ("api", vec!["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port"]),
        ("worker", vec!["-m", "app.worker"]),
    ] {
        let mut cmd = hidden(&python);
        cmd.args(&args);
        if name == "api" {
            cmd.arg(api_port.to_string());
        }
        env(&mut cmd);
        let out = log_file(&logs, &format!("{name}.log")).map_err(e("log"))?;
        let err = out.try_clone().map_err(e("log"))?;
        let child = cmd
            .stdout(out)
            .stderr(err)
            .spawn()
            .map_err(e(&format!("Không chạy được {name}")))?;
        #[cfg(windows)]
        job.add(&child);
        children.push(child);
    }

    let services = Services {
        children,
        pg_ctl,
        pgdata,
        #[cfg(windows)]
        _job: job,
    };
    // Wait for the API (first start: Python imports and schema creation).
    let base = format!("http://127.0.0.1:{api_port}");
    let deadline = Instant::now() + Duration::from_secs(180);
    while Instant::now() < deadline {
        if ureq::get(&format!("{base}/api/health")).call().is_ok() {
            return Ok((services, format!("{base}/auth?token={token}")));
        }
        thread::sleep(Duration::from_millis(400));
    }
    let mut services = services;
    services.stop();
    Err("Máy chủ ứng dụng không khởi động được trong 3 phút. Xem logs/api.log.".into())
}

/// The app window. Downloads (forms, assets) are saved to the user's Downloads folder and shown
/// in Explorer; links that would open a new window load here if they are the app's own (a
/// download), else open in the default browser.
fn main_window(app: &tauri::App) -> tauri::Result<()> {
    let nav = app.handle().clone();
    let downloads = app.path().download_dir().ok();
    WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("Agribank Assistant")
        .inner_size(1366.0, 860.0)
        .min_inner_size(1024.0, 640.0)
        .center()
        .on_new_window(move |url, _| {
            if is_app_url(&url) {
                if let Some(w) = nav.get_webview_window("main") {
                    let _ = w.navigate(url);
                }
            } else if matches!(url.scheme(), "http" | "https") {
                open_in_browser(url.as_str());
            }
            NewWindowResponse::Deny
        })
        .on_download(move |_, event| {
            match event {
                DownloadEvent::Requested { destination, .. } => {
                    if let Some(dir) = &downloads {
                        let name = destination
                            .file_name()
                            .map(|n| n.to_string_lossy().into_owned())
                            .unwrap_or_else(|| "tai-ve".into());
                        *destination = unique_path(dir, &name);
                    }
                }
                DownloadEvent::Finished { path: Some(path), success: true, .. } => {
                    reveal(&path);
                }
                _ => {}
            }
            true
        })
        .build()?;
    Ok(())
}

fn is_app_url(url: &Url) -> bool {
    matches!(url.host_str(), Some("127.0.0.1" | "localhost" | "tauri.localhost"))
}

/// "Mẫu 17.docx", then "Mẫu 17 (1).docx", ... in `dir`.
fn unique_path(dir: &Path, name: &str) -> PathBuf {
    let first = dir.join(name);
    if !first.exists() {
        return first;
    }
    let (stem, ext) = match name.rsplit_once('.') {
        Some((s, e)) => (s.to_string(), format!(".{e}")),
        None => (name.to_string(), String::new()),
    };
    (1..)
        .map(|i| dir.join(format!("{stem} ({i}){ext}")))
        .find(|p| !p.exists())
        .unwrap_or(first)
}

#[cfg(windows)]
fn reveal(path: &Path) {
    use std::os::windows::process::CommandExt;
    let _ = Command::new("explorer")
        .raw_arg(format!("/select,\"{}\"", path.display()))
        .spawn();
}

#[cfg(windows)]
fn open_in_browser(url: &str) {
    let _ = Command::new("rundll32").args(["url.dll,FileProtocolHandler", url]).spawn();
}

#[cfg(not(windows))]
fn reveal(_: &Path) {}

#[cfg(not(windows))]
fn open_in_browser(_: &str) {}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(State::default())
        .setup(|app| {
            let handle = app.handle().clone();
            main_window(app)?;
            // dunce: plain C:\... paths; initdb cannot handle the \\?\ form resource_dir gives.
            let install = dunce::simplified(&app.path().resource_dir()?).to_path_buf();
            let runtime = install.join("runtime");
            let data = match writable(&install.join("data")) {
                Some(d) => d,
                None => {
                    let d = dunce::simplified(&app.path().app_local_data_dir()?).to_path_buf();
                    fs::create_dir_all(&d)?;
                    d
                }
            };
            let addon = addon_dir()
                .unwrap_or_else(|| install.parent().unwrap_or(&install).join("Agribank Docling"));
            thread::spawn(move || match start(&runtime, &data, &addon) {
                Ok((services, url)) => {
                    *handle.state::<State>().0.lock().unwrap() = Some(services);
                    if let (Some(w), Ok(url)) = (handle.get_webview_window("main"), Url::parse(&url)) {
                        let _ = w.navigate(url);
                    }
                }
                Err(msg) => {
                    handle
                        .dialog()
                        .message(format!("{msg}\n\nThư mục dữ liệu: {}", data.display()))
                        .title("Agribank Assistant không khởi động được")
                        .kind(MessageDialogKind::Error)
                        .blocking_show();
                    handle.exit(1);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build the app");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(mut s) = handle.state::<State>().0.lock().unwrap().take() {
                s.stop();
            }
        }
    });
}

/// Child processes in a job that is closed with the shell: if the shell crashes or is killed,
/// Windows ends the API and the worker too. (Postgres is detached by pg_ctl and stopped
/// explicitly; a leftover one is stopped on the next start.)
#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    pub struct Job(HANDLE);
    unsafe impl Send for Job {}

    impl Job {
        pub fn new() -> std::io::Result<Self> {
            unsafe {
                let h = CreateJobObjectW(std::ptr::null(), std::ptr::null());
                if h.is_null() {
                    return Err(std::io::Error::last_os_error());
                }
                let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                let ok = SetInformationJobObject(
                    h,
                    JobObjectExtendedLimitInformation,
                    &info as *const _ as *const _,
                    std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                );
                if ok == 0 {
                    CloseHandle(h);
                    return Err(std::io::Error::last_os_error());
                }
                Ok(Job(h))
            }
        }

        pub fn add(&self, child: &Child) {
            unsafe {
                AssignProcessToJobObject(self.0, child.as_raw_handle() as HANDLE);
            }
        }
    }

    impl Drop for Job {
        fn drop(&mut self) {
            unsafe {
                CloseHandle(self.0);
            }
        }
    }
}
