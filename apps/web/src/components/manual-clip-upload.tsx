"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ManualAssetStatusTag } from "@/components/tags";
import { ProgressBar } from "@/components/progress-bar";
import type { ManualAssetStatus } from "@/lib/types";

export type UploadScene = {
  id: string;
  scene_order: number;
  duration_seconds: number;
  manual_asset_status: ManualAssetStatus;
  manual_asset_error: string | null;
  uploaded_filename: string | null;
};

type UploadState = {
  phase: "idle" | "preparing" | "uploading" | "saving" | "done" | "error";
  progress: number;
  message: string;
};

const IDLE: UploadState = { phase: "idle", progress: 0, message: "" };

type PrepareResponse = {
  mode: "r2" | "local";
  key: string;
  uploadUrl: string;
  headers: Record<string, string>;
};

async function errorMessage(response: Response): Promise<string> {
  const text = await response.text();
  return text.trim() || `Permintaan gagal (${response.status}).`;
}

function putWithProgress(
  url: string,
  headers: Record<string, string>,
  file: File,
  onProgress: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("PUT", url);
    for (const [name, value] of Object.entries(headers)) {
      request.setRequestHeader(name, value);
    }
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        resolve();
      } else {
        reject(new Error(`Unggahan gagal (${request.status}). Coba lagi.`));
      }
    };
    request.onerror = () => reject(new Error("Koneksi unggahan terputus. Coba lagi."));
    request.onabort = () => reject(new Error("Unggahan dibatalkan."));
    request.send(file);
  });
}

export function ManualClipUpload({
  jobId,
  scenes,
  allowedExtensions,
  maxSizeMb,
  disabled,
}: {
  jobId: string;
  scenes: UploadScene[];
  allowedExtensions: string[];
  maxSizeMb: number;
  disabled: boolean;
}) {
  const router = useRouter();
  const [states, setStates] = useState<Record<string, UploadState>>({});

  function setSceneState(sceneId: string, value: UploadState) {
    setStates((current) => ({ ...current, [sceneId]: value }));
  }

  async function upload(scene: UploadScene, file: File) {
    const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
    if (!allowedExtensions.includes(extension)) {
      setSceneState(scene.id, {
        phase: "error",
        progress: 0,
        message: `Format .${extension || "?"} tidak didukung. Gunakan ${allowedExtensions
          .map((item) => `.${item}`)
          .join(", ")}.`,
      });
      return;
    }
    if (file.size > maxSizeMb * 1024 * 1024) {
      setSceneState(scene.id, {
        phase: "error",
        progress: 0,
        message: `Ukuran ${(file.size / (1024 * 1024)).toFixed(1)} MB melebihi batas ${maxSizeMb} MB.`,
      });
      return;
    }

    try {
      setSceneState(scene.id, { phase: "preparing", progress: 0, message: "Menyiapkan unggahan" });
      const prepare = await fetch(`/api/jobs/${jobId}/scenes/${scene.id}/clip`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: file.name,
          size: file.size,
          contentType: file.type,
        }),
      });
      if (!prepare.ok) {
        throw new Error(await errorMessage(prepare));
      }
      const data = (await prepare.json()) as PrepareResponse;
      setSceneState(scene.id, { phase: "uploading", progress: 0, message: "Mengunggah klip" });
      await putWithProgress(data.uploadUrl, data.headers, file, (progress) =>
        setSceneState(scene.id, { phase: "uploading", progress, message: "Mengunggah klip" }),
      );

      setSceneState(scene.id, { phase: "saving", progress: 100, message: "Mencatat klip" });
      const complete = await fetch(`/api/jobs/${jobId}/scenes/${scene.id}/clip/complete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          key: data.key,
          filename: file.name,
          size: file.size,
          mime: file.type || data.headers["Content-Type"],
        }),
      });
      if (!complete.ok) {
        throw new Error(await errorMessage(complete));
      }
      const result = (await complete.json()) as {
        allUploaded?: boolean;
        finalized?: boolean;
        finalizeMessage?: string | null;
      };
      setSceneState(scene.id, {
        phase: "done",
        progress: 100,
        message: result.finalized
          ? "Semua klip lengkap. Job diteruskan ke perakitan."
          : result.allUploaded
            ? `Klip tercatat, tetapi job belum diteruskan: ${result.finalizeMessage ?? "cek status job"}.`
            : "Klip tercatat. Unggah scene lainnya.",
      });
      router.refresh();
    } catch (error) {
      setSceneState(scene.id, {
        phase: "error",
        progress: 0,
        message: error instanceof Error ? error.message : String(error),
      });
    }
  }

  return (
    <ul className="mt-2 divide-y divide-rule">
      {scenes.map((scene) => {
        const state = states[scene.id] ?? IDLE;
        const busy =
          state.phase === "preparing" || state.phase === "uploading" || state.phase === "saving";
        const inputId = `klip-scene-${scene.id}`;
        return (
          <li key={scene.id} className="py-5">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <p className="font-serif text-xl font-medium text-ink">Scene {scene.scene_order}</p>
              <ManualAssetStatusTag status={scene.manual_asset_status} />
              <span className="text-xs text-muted">
                target {Number(scene.duration_seconds).toFixed(1)} detik
              </span>
            </div>
            {scene.uploaded_filename ? (
              <p className="mt-1 text-sm text-muted">
                File saat ini: <span className="text-ink">{scene.uploaded_filename}</span>
              </p>
            ) : null}
            {scene.manual_asset_error ? (
              <p
                role="alert"
                className="mt-2 max-w-3xl border-l-2 border-accent pl-3 text-sm break-words text-accent"
              >
                {scene.manual_asset_error}
              </p>
            ) : null}
            {disabled ? (
              <p className="mt-2 text-sm text-muted">
                Unggahan ditutup selama job diproses. Halaman ini diperbarui otomatis saat job
                kembali menunggu klip.
              </p>
            ) : (
              <div className="mt-3 max-w-xl">
                <label htmlFor={inputId} className="block text-sm font-medium text-ink">
                  Pilih klip scene {scene.scene_order}
                </label>
                <input
                  id={inputId}
                  type="file"
                  accept={allowedExtensions
                    .map((extension) => `.${extension}`)
                    .concat(["video/mp4", "video/quicktime", "video/webm"])
                    .join(",")}
                  disabled={busy}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) {
                      void upload(scene, file);
                    }
                    event.target.value = "";
                  }}
                  className="mt-1 block min-h-11 w-full cursor-pointer border border-rule-strong bg-surface px-3 py-2 text-sm text-ink file:mr-3 file:cursor-pointer file:border-0 file:bg-transparent file:text-sm file:font-medium file:text-accent hover:border-ink disabled:cursor-not-allowed disabled:text-muted"
                />
                <p className="mt-1 text-xs text-muted">
                  {allowedExtensions.map((extension) => extension.toUpperCase()).join(", ")}, maksimal{" "}
                  {maxSizeMb} MB. Audio klip dibuang saat perakitan.
                </p>
              </div>
            )}
            {state.phase !== "idle" ? (
              <div className="mt-3 max-w-xl">
                {busy ? (
                  <ProgressBar value={state.progress} label={`Unggahan scene ${scene.scene_order}`} />
                ) : null}
                <p
                  aria-live="polite"
                  className={`mt-1 text-sm ${
                    state.phase === "error" ? "text-accent" : "text-muted"
                  }`}
                >
                  {state.message}
                </p>
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
