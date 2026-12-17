// Tombol notifikasi di dashboard pawang. Teks dan kunci server datang dari window.NOTIF_PAWANG.
(function () {
    const { kunci, url, csrf, teks } = window.NOTIF_PAWANG;
    const baris = document.getElementById("notif-baris");
    const ket = document.getElementById("notif-ket");
    const tombol = document.getElementById("btn-notif");

    const iPhone = /iPhone|iPad|iPod/.test(navigator.userAgent);
    const terpasang = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;

    function tampilkan(keadaan) {
        baris.dataset.keadaan = keadaan;
        ket.textContent = teks[keadaan];
        tombol.hidden = !["mati", "nyala", "gagal"].includes(keadaan);
        tombol.disabled = false;
        tombol.textContent = keadaan === "nyala" ? teks.btn_matikan : teks.btn_nyalakan;
    }

    const keBytes = (b64) =>
        Uint8Array.from(atob(b64.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

    function samaKunci(langganan) {
        const lama = langganan.options && langganan.options.applicationServerKey;
        if (!lama) return true;
        const a = new Uint8Array(lama);
        const b = keBytes(kunci);
        return a.length === b.length && a.every((x, i) => x === b[i]);
    }

    async function kirimKeServer(method, isi) {
        const resp = await fetch(url, {
            method,
            headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
            body: isi ? JSON.stringify(isi) : undefined,
        });
        if (!resp.ok) throw new Error(String(resp.status));
    }

    async function daftar() {
        const sw = await navigator.serviceWorker.ready;
        let langganan = await sw.pushManager.getSubscription();
        if (langganan && !samaKunci(langganan)) {
            await langganan.unsubscribe(); // Kunci server berganti, langganan lama tidak berlaku
            langganan = null;
        }
        if (!langganan) {
            langganan = await sw.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: keBytes(kunci),
            });
        }
        await kirimKeServer("POST", langganan.toJSON());
        tampilkan("nyala");
    }

    async function matikan() {
        const sw = await navigator.serviceWorker.ready;
        const langganan = await sw.pushManager.getSubscription();
        await kirimKeServer("DELETE");
        if (langganan) await langganan.unsubscribe();
        tampilkan("mati");
    }

    tombol.addEventListener("click", async () => {
        tombol.disabled = true;
        try {
            if (baris.dataset.keadaan === "nyala") {
                await matikan();
            } else if ((await Notification.requestPermission()) === "granted") {
                await daftar();
            } else {
                tampilkan(Notification.permission === "denied" ? "ditolak" : "mati");
            }
        } catch (err) {
            tampilkan("gagal");
        }
    });

    (async () => {
        if (!("serviceWorker" in navigator && "PushManager" in window && "Notification" in window)) {
            tampilkan(iPhone && !terpasang ? "iphone" : "tidak_didukung");
        } else if (Notification.permission === "denied") {
            tampilkan("ditolak");
        } else {
            tampilkan("mati");
            try {
                // Setelah login ulang, HP yang pernah dinyalakan didaftarkan lagi tanpa ditanya.
                const sw = await navigator.serviceWorker.ready;
                if (await sw.pushManager.getSubscription()) await daftar();
            } catch (err) {
                tampilkan("gagal");
            }
        }
    })();
})();
