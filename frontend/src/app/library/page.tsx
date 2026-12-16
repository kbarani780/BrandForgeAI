"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  FolderOpen,
  Globe,
  Image as ImageIcon,
  Loader2,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { Header } from "@/components/Header";
import {
  deleteMediaAsset,
  generateMediaAsset,
  getMediaProviderStatus,
  listBrandStrategies,
  listMediaAssets,
  resolveMediaPreviewUrl,
  syncMediaAssetToPublic,
  uploadMediaAsset,
} from "@/lib/api";
import { BrandStrategySummary, MediaAsset, MediaProviderStatus } from "@/types";

export default function ContentLibraryPage() {
  const [assets, setAssets] = useState<MediaAsset[]>([]);
  const [statusInfo, setStatusInfo] = useState<MediaProviderStatus | null>(null);
  const [strategies, setStrategies] = useState<BrandStrategySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [brokenAssetIds, setBrokenAssetIds] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [uploading, setUploading] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [externalUrl, setExternalUrl] = useState("");
  const [selectedBrand, setSelectedBrand] = useState("");
  const [selectedPlatform, setSelectedPlatform] = useState("instagram");

  // AI Image generation request state
  const [promptTopic, setPromptTopic] = useState("");
  const [generating, setGenerating] = useState(false);
  const [generatedPromptHint, setGeneratedPromptHint] = useState<string | null>(null);
  const [lastModelUsed, setLastModelUsed] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadLibrary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [assetList, provStatus, stratList] = await Promise.all([
        listMediaAssets(),
        getMediaProviderStatus(),
        listBrandStrategies(0, 25),
      ]);
      setAssets(assetList);
      setStatusInfo(provStatus);
      setStrategies(stratList);
      if (stratList[0] && !selectedBrand) {
        setSelectedBrand(stratList[0].brand_name);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Content Library.");
    } finally {
      setLoading(false);
    }
  }, [selectedBrand]);

  useEffect(() => {
    loadLibrary();
  }, [loadLibrary]);

  const handleFileUpload = async (file: File) => {
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read file."));
        reader.readAsDataURL(file);
      });
      await uploadMediaAsset({
        filename: file.name,
        mime_type: file.type || "image/png",
        data_base64: dataUrl,
        brand_name: selectedBrand || undefined,
        platform_target: selectedPlatform,
      });
      setNotice(`Uploaded "${file.name}" to Content Library.`);
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleRegisterExternal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!externalUrl.trim()) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      await uploadMediaAsset({
        filename: externalUrl.split("/").pop()?.split("?")[0] || "external-asset.jpg",
        mime_type: "image/jpeg",
        external_url: externalUrl.trim(),
        brand_name: selectedBrand || undefined,
        platform_target: selectedPlatform,
      });
      setExternalUrl("");
      setNotice("Public HTTPS image URL added to Content Library.");
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to register external HTTPS URL.");
    } finally {
      setUploading(false);
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!promptTopic.trim()) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    setGeneratedPromptHint(null);
    try {
      const res = await generateMediaAsset({
        brand_name: selectedBrand || "BrandForge AI",
        platform: selectedPlatform,
        topic: promptTopic.trim(),
      });
      if (res.status === "generated") {
        setLastModelUsed(res.model || null);
        setNotice(res.message);
        setPromptTopic("");
        await loadLibrary();
      } else {
        setError(res.message);
        setGeneratedPromptHint(res.prompt);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Image generation request failed.");
    } finally {
      setGenerating(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteMediaAsset(id);
      setAssets((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete asset.");
    }
  };

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Content Library"
        subtitle="Manage uploaded visuals, public HTTPS media URLs, and configurable AI image generation"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-6xl w-full mx-auto space-y-6">
        {/* Provider Transparency Banner */}
        {statusInfo && (
          <div className="p-4 rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-semibold text-slate-900 dark:text-slate-100">
                {statusInfo.configured ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                ) : (
                  <AlertCircle className="w-4 h-4 text-amber-500" />
                )}
                <span>
                  Image Provider:{" "}
                  {statusInfo.configured
                    ? `${statusInfo.provider.toUpperCase()} (${statusInfo.model || "configured"}${statusInfo.quality ? ` · ${statusInfo.quality}` : ""}${statusInfo.output_format ? ` · ${statusInfo.output_format.toUpperCase()}` : ""})`
                    : statusInfo.configuration_error
                      ? `${statusInfo.provider.toUpperCase()} Config Warning`
                      : "Not Configured (Upload & Library Mode Active)"}
                </span>
              </div>
              <p className="text-slate-600 dark:text-slate-400">
                {statusInfo.configuration_error || statusInfo.text_model_note}
                {statusInfo.configured && statusInfo.auto_generate_enabled
                  ? " Auto-generation is enabled for new drafts."
                  : ""}
              </p>
            </div>
            <span className="px-3 py-1 rounded-full bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 font-medium shrink-0">
              Public HTTPS Base:{" "}
              {statusInfo.public_media_https_configured ? "Configured" : "Local Preview Only"}
            </span>
          </div>
        )}

        {error && (
          <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs space-y-2">
            <p className="font-medium">{error}</p>
            {generatedPromptHint && (
              <div className="p-2.5 rounded-lg bg-white/70 dark:bg-slate-900/60 border border-rose-500/20 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <strong className="text-[11px]">Prepared Visual Prompt:</strong>
                  <CopyButton
                    variant="card"
                    text={generatedPromptHint}
                    label="Copy Prompt"
                    ariaLabel="Copy prepared visual prompt"
                    tooltip="Copy complete visual prompt"
                  />
                </div>
                <p className="text-[11px] opacity-90 whitespace-pre-line">{generatedPromptHint}</p>
              </div>
            )}
          </div>
        )}

        {notice && (
          <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300 text-xs">
            {notice}{lastModelUsed ? ` (${lastModelUsed})` : ""}
          </div>
        )}

        {/* Upload / Register / Generate Controls */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Upload & External HTTPS URL */}
          <div className="p-5 rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] space-y-4">
            <h2 className="text-sm font-bold flex items-center gap-2">
              <Upload className="w-4 h-4 text-brand-500" />
              Add Image Asset
            </h2>

            <div className="grid grid-cols-2 gap-2 text-xs">
              <select
                value={selectedBrand}
                onChange={(e) => setSelectedBrand(e.target.value)}
                className="px-3 py-2 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900"
              >
                <option value="">Any Brand</option>
                {strategies.map((s) => (
                  <option key={s.strategy_id} value={s.brand_name}>
                    {s.brand_name}
                  </option>
                ))}
              </select>
              <select
                value={selectedPlatform}
                onChange={(e) => setSelectedPlatform(e.target.value)}
                className="px-3 py-2 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900"
              >
                <option value="instagram">Instagram (1024x1024)</option>
                <option value="linkedin">LinkedIn (1200x628)</option>
                <option value="facebook">Facebook (1200x630)</option>
              </select>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) handleFileUpload(file);
                e.target.value = "";
              }}
            />

            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="w-full py-2.5 rounded-xl border border-dashed border-brand-400 bg-brand-50/50 dark:bg-brand-500/10 hover:bg-brand-100/50 dark:hover:bg-brand-500/20 text-brand-700 dark:text-brand-300 text-xs font-semibold flex items-center justify-center gap-2"
            >
              {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
              Upload PNG, JPEG, or WEBP from Device
            </button>

            <form onSubmit={handleRegisterExternal} className="flex gap-2">
              <input
                type="url"
                value={externalUrl}
                onChange={(e) => setExternalUrl(e.target.value)}
                placeholder="https://example.com/public-post-image.jpg"
                className="flex-1 px-3 py-2 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs"
              />
              <button
                type="submit"
                disabled={uploading || !externalUrl.trim()}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 dark:bg-slate-800 text-white text-xs font-semibold disabled:opacity-50"
              >
                <Globe className="w-3.5 h-3.5" />
                Save HTTPS URL
              </button>
            </form>
          </div>

          {/* Configurable AI Visual Generator */}
          <form
            onSubmit={handleGenerate}
            className="p-5 rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] space-y-4"
          >
            <h2 className="text-sm font-bold flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-accent-purple" />
              Generate Visual via Image Provider
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Builds a platform-sized visual prompt matching your brand style. Uses the configured{" "}
              <code>IMAGE_PROVIDER</code> (default <code>local_card</code>) when enabled; images are branded cards drawn on the server, with no external image API.
            </p>
            <textarea
              rows={3}
              value={promptTopic}
              onChange={(e) => setPromptTopic(e.target.value)}
              placeholder="Describe the visual theme: e.g. Solar-powered autonomous farm robot at golden hour..."
              className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900 text-xs"
            />
            <button
              type="submit"
              disabled={generating || !promptTopic.trim()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple text-white text-xs font-semibold disabled:opacity-50"
            >
              {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <ImageIcon className="w-4 h-4" />}
              Generate Platform Image
            </button>
          </form>
        </div>

        {/* Asset Grid */}
        <section className="space-y-3">
          <h2 className="text-sm font-bold flex items-center gap-2">
            <FolderOpen className="w-4 h-4 text-brand-500" />
            Stored Visual Assets ({assets.length})
          </h2>

          {loading ? (
            <div className="py-12 text-center text-xs text-slate-500">Loading library assets...</div>
          ) : assets.length === 0 ? (
            <div className="p-10 rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] text-center text-xs text-slate-500">
              No media assets stored yet. Upload an image or register a public HTTPS URL above.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {assets.map((asset) => (
                <div
                  key={asset.id}
                  className="rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#0d1322] overflow-hidden flex flex-col"
                >
                  <div className="h-44 bg-slate-100 dark:bg-slate-900 relative flex items-center justify-center">
                    {brokenAssetIds[asset.id] ? (
                      <div className="flex flex-col items-center justify-center text-slate-400 text-[11px] px-4 text-center gap-1">
                        <ImageIcon className="w-6 h-6 opacity-60" />
                        <span>Image file unavailable on disk</span>
                      </div>
                    ) : (
                      /* eslint-disable-next-line @next/next/no-img-element */
                      <img
                        src={resolveMediaPreviewUrl(asset.preview_url)}
                        alt={asset.filename}
                        onError={() => setBrokenAssetIds((prev) => ({ ...prev, [asset.id]: true }))}
                        className="w-full h-full object-cover"
                      />
                    )}
                  </div>
                  <div className="p-3.5 space-y-2 text-xs flex-1 flex flex-col justify-between">
                    <div>
                      <div className="font-semibold truncate">{asset.filename}</div>
                      <div className="text-[11px] text-slate-500 flex items-center gap-2 mt-0.5">
                        <span className="uppercase font-medium">{asset.provider}</span>
                        {asset.width && asset.height && (
                          <span>
                            {asset.width}x{asset.height}
                          </span>
                        )}
                      </div>
                    </div>
                    {asset.last_sync_error && (
                      <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/20 text-[11px] text-rose-700 dark:text-rose-300">
                        {asset.last_sync_error}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                      <span
                        className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                          asset.public_upload_status === "public_ready" || asset.public_https_url
                            ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                            : asset.public_upload_status === "failed"
                              ? "bg-rose-500/10 text-rose-700 dark:text-rose-300"
                              : asset.public_upload_status === "uploading"
                                ? "bg-sky-500/10 text-sky-700 dark:text-sky-300"
                                : asset.public_upload_status === "pending"
                                  ? "bg-amber-500/10 text-amber-700 dark:text-amber-300"
                                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                        }`}
                      >
                        {asset.public_upload_status === "public_ready" || asset.public_https_url
                          ? "Public Image Ready"
                          : asset.public_upload_status === "failed"
                            ? "Upload Failed"
                            : asset.public_upload_status === "uploading"
                              ? "Uploading"
                              : asset.public_upload_status === "pending"
                                ? "Upload Pending"
                                : "Local Only"}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {!asset.public_https_url && statusInfo?.storage_configured && (
                          <button
                            type="button"
                            disabled={syncingId === asset.id}
                            onClick={async () => {
                              setSyncingId(asset.id);
                              setError(null);
                              try {
                                const synced = await syncMediaAssetToPublic(asset.id);
                                setAssets((prev) => prev.map((a) => (a.id === synced.id ? synced : a)));
                                setNotice("Uploaded image to Get Pronto public hosting.");
                              } catch (err) {
                                setError(err instanceof Error ? err.message : "Get Pronto upload failed.");
                                loadLibrary();
                              } finally {
                                setSyncingId(null);
                              }
                            }}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-brand-600/15 text-brand-700 dark:text-brand-300 hover:bg-brand-600/25 text-[10px] font-semibold disabled:opacity-50"
                          >
                            {syncingId === asset.id ? (
                              <Loader2 className="w-3 h-3 animate-spin" />
                            ) : (
                              <Globe className="w-3 h-3" />
                            )}
                            {asset.public_upload_status === "failed" ? "Retry Upload" : "Upload to Get Pronto"}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleDelete(asset.id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-500"
                          aria-label={`Delete ${asset.filename}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
