// QEMU lab only. Uses the public owly-radio backend as in Owly's MIT
// crates/owly-radio/tests/hwsim.rs (b611c302); see ../OWLY-LICENSE.
use owly_radio::{
    config::Config,
    injection::Injection,
    quirks::Quirks,
    radio::Backend,
    rundir::RunDir,
    sys::{Ops, System},
};
use std::{fs, path::Path, sync::Arc, time::Duration};

#[tokio::main(flavor = "current_thread")]
async fn main() {
    let side = std::env::args().nth(1).unwrap();
    assert!(matches!(side.as_str(), "camera" | "phone"));
    assert_eq!(
        fs::read_to_string("/proc/sys/kernel/osrelease")
            .unwrap()
            .trim(),
        "4.19.124-nova-virt"
    );
    assert_eq!(System.driver(&side).as_deref(), Some("mac80211_hwsim"));
    let mut settings = Config {
        station: Some(side.clone()),
        reconnect_after: Some(false),
        channels: Some(vec![6]),
        ..Config::default()
    }
    .settings(RunDir::new(format!("/run/{side}")))
    .unwrap();
    settings.quirks = Quirks::parse(
        r#"
        [drivers.mac80211_hwsim]
        status = "tested"
        mode = "exclusive"
        channels = [6]
        [drivers."*"]
        status = "untested"
        mode = "shared"
    "#,
    )
    .unwrap();
    let mut radio = Injection::new(Arc::new(System), settings);
    let mut link = radio.up().await.unwrap();
    let peer = tokio::time::timeout(
        Duration::from_secs(30),
        link.peers.wait_for(|p| !p.is_empty()),
    )
    .await
    .expect("no simulated AWDL peer")
    .unwrap()[0]
        .mac
        .link_local();
    fs::write(format!("/tmp/{side}.peer"), peer.to_string()).unwrap();
    println!("AWDL_PEER_PASS {side}");
    while !Path::new(&format!("/tmp/{side}.stop")).exists() {
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
    radio.down().await.unwrap();
    assert!(!System.exists("awdl0"));
    assert_eq!(System.iface_type(&side).as_deref(), Some("managed"));
    println!("RADIO_DOWN_PASS {side}");
}
