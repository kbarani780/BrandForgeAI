"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  Clock,
  History,
  MessageSquare,
  ShieldCheck,
  UserCheck,
  XCircle,
} from "lucide-react";
import {
  BrandApprovalOverview,
  getWhatsAppStatus,
  listBrandApprovals,
  listWhatsAppApprovalEvents,
  listWhatsAppApprovalRequests,
  sendMockTestApprovalNotification,
  setBrandPrimaryApprover,
  testWhatsAppConnection,
  updateBrandApprovalEnabled,
  WhatsAppApprovalEventItem,
  WhatsAppApprovalRequestItem,
  WhatsAppIntegrationStatus,
} from "@/lib/api";

export function WhatsAppApprovalCenter() {
  const [brands, setBrands] = useState<BrandApprovalOverview[]>([]);
  const [waStatus, setWaStatus] = useState<WhatsAppIntegrationStatus | null>(null);
  const [testingConnection, setTestingConnection] = useState(false);
  const [pendingRequests, setPendingRequests] = useState<WhatsAppApprovalRequestItem[]>([]);
  const [events, setEvents] = useState<WhatsAppApprovalEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [mockPreview, setMockPreview] = useState<string | null>(null);

  const [editingBrand, setEditingBrand] = useState<BrandApprovalOverview | null>(null);
  const [approverName, setApproverName] = useState("");
  const [approverPhone, setApproverPhone] = useState("");
  const [phoneVerified, setPhoneVerified] = useState(true);
  const [saving, setSaving] = useState(false);

  const [activeTab, setActiveTab] = useState<"brands" | "pending" | "history">("brands");
  const isMockMode = brands.length === 0 ? true : brands.some((b) => b.mock_mode);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [bData, rData, eData, sData] = await Promise.all([
        listBrandApprovals(),
        listWhatsAppApprovalRequests({ status: "pending" }),
        listWhatsAppApprovalEvents(),
        getWhatsAppStatus().catch(() => null),
      ]);
      setBrands(bData);
      setPendingRequests(rData);
      setEvents(eData);
      setWaStatus(sData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load WhatsApp approval settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleToggleEnabled = async (brand: BrandApprovalOverview) => {
    setError(null);
    setStatusNotice(null);
    try {
      const updated = await updateBrandApprovalEnabled(brand.brand_id, !brand.enabled);
      setBrands((prev) => prev.map((b) => (b.brand_id === updated.brand_id ? updated : b)));
      setStatusNotice(
        `${updated.brand_name}: WhatsApp approval ${updated.enabled ? "enabled" : "disabled"} (local mock mode).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update approval setting.");
    }
  };

  const handleOpenEdit = (brand: BrandApprovalOverview) => {
    setEditingBrand(brand);
    setApproverName(brand.primary_approver?.display_name || "");
    setApproverPhone("");
    setPhoneVerified(brand.primary_approver?.phone_verified ?? true);
    setError(null);
  };

  const handleSaveApprover = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingBrand) return;
    setSaving(true);
    setError(null);
    setStatusNotice(null);
    try {
      const updated = await setBrandPrimaryApprover(editingBrand.brand_id, {
        display_name: approverName.trim(),
        phone_number_e164: approverPhone.trim(),
        phone_verified: phoneVerified,
      });
      setBrands((prev) => prev.map((b) => (b.brand_id === updated.brand_id ? updated : b)));
      setEditingBrand(null);
      setStatusNotice(
        `Updated primary approver for ${updated.brand_name}. Any previous pending requests were invalidated.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save primary approver.");
    } finally {
      setSaving(false);
    }
  };

  const handleTestNotification = async (brand: BrandApprovalOverview) => {
    setError(null);
    setStatusNotice(null);
    setMockPreview(null);
    try {
      const res = await sendMockTestApprovalNotification(brand.brand_id);
      setMockPreview(res.message_preview);
      setStatusNotice(
        `Mock notification ${res.delivery_status} to ${res.recipient_masked} (no real WhatsApp message sent).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send mock test notification.");
    }
  };

  const handleTestConnection = async () => {
    setError(null);
    setStatusNotice(null);
    setTestingConnection(true);
    try {
      const res = await testWhatsAppConnection();
      if (res.ok) {
        setStatusNotice(res.message);
      } else {
        setError(res.message);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to test WhatsApp connection.");
    } finally {
      setTestingConnection(false);
    }
  };

  return (
    <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-800">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
            <MessageSquare className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-100">
              Brand WhatsApp Approval Center
            </h3>
            <p className="text-xs text-slate-400">
              Primary Approver policy — one designated verified approver per brand
            </p>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-full border ${
            isMockMode
              ? "text-amber-300 bg-amber-500/10 border-amber-500/30"
              : "text-emerald-300 bg-emerald-500/10 border-emerald-500/30"
          }`}
        >
          <AlertTriangle className="w-3.5 h-3.5" />
          {isMockMode ? "MOCK MODE (No Live WhatsApp)" : "LIVE PROVIDER CONFIGURED"}
        </span>
      </div>

      {waStatus && (
        <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 text-xs text-slate-300 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
              <span className="font-semibold text-slate-100">
                Provider: <span className="uppercase">{waStatus.provider}</span>{" "}
                ({waStatus.mock_mode ? "Mock Mode Active" : "Meta Cloud API Active"} ·{" "}
                {waStatus.graph_api_version})
              </span>
            </div>
            {waStatus.can_manage_global && (
              <button
                type="button"
                disabled={testingConnection}
                onClick={handleTestConnection}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-medium text-slate-200 disabled:opacity-50"
              >
                {testingConnection ? "Testing..." : "Test Connection"}
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] text-slate-400">
            <div>
              WABA ID:{" "}
              <span className="text-slate-200 font-mono">
                {waStatus.business_account_id_masked || "Not set"}
              </span>
            </div>
            <div>
              Phone ID:{" "}
              <span className="text-slate-200 font-mono">
                {waStatus.phone_number_id_masked || "Not set"}
              </span>
            </div>
            <div>
              Webhook Verify:{" "}
              <span className={waStatus.webhook_verify_token_configured ? "text-emerald-300" : "text-amber-300"}>
                {waStatus.webhook_verify_token_configured ? "Configured" : "Not set"}
              </span>
            </div>
            <div>
              App Secret:{" "}
              <span className={waStatus.meta_webhook_secret_configured ? "text-emerald-300" : "text-amber-300"}>
                {waStatus.meta_webhook_secret_configured ? "Configured" : "Not set"}
              </span>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
          <XCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {statusNotice && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusNotice}</span>
        </div>
      )}

      <div className="flex items-center gap-2 text-xs">
        <button
          type="button"
          onClick={() => setActiveTab("brands")}
          className={`px-3 py-1.5 rounded-lg font-medium transition-colors ${
            activeTab === "brands"
              ? "bg-brand-500/20 text-brand-300 border border-brand-500/40"
              : "bg-slate-900/60 text-slate-400 border border-slate-800 hover:text-slate-200"
          }`}
        >
          Brand Approvers ({brands.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("pending")}
          className={`px-3 py-1.5 rounded-lg font-medium transition-colors inline-flex items-center gap-1.5 ${
            activeTab === "pending"
              ? "bg-brand-500/20 text-brand-300 border border-brand-500/40"
              : "bg-slate-900/60 text-slate-400 border border-slate-800 hover:text-slate-200"
          }`}
        >
          <Clock className="w-3.5 h-3.5" />
          Pending Requests ({pendingRequests.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("history")}
          className={`px-3 py-1.5 rounded-lg font-medium transition-colors inline-flex items-center gap-1.5 ${
            activeTab === "history"
              ? "bg-brand-500/20 text-brand-300 border border-brand-500/40"
              : "bg-slate-900/60 text-slate-400 border border-slate-800 hover:text-slate-200"
          }`}
        >
          <History className="w-3.5 h-3.5" />
          Approval History ({events.length})
        </button>
      </div>

      {loading ? (
        <p className="text-xs text-slate-400 py-4">Loading WhatsApp approval center...</p>
      ) : activeTab === "brands" ? (
        <div className="space-y-3">
          {brands.length === 0 ? (
            <p className="text-xs text-slate-400 py-2">
              No brands found. Create a Brand Strategy first to configure its primary approver.
            </p>
          ) : (
            brands.map((brand) => (
              <div
                key={brand.brand_id}
                className="p-4 rounded-2xl bg-slate-900/60 border border-slate-800/80 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="text-sm font-semibold text-slate-100">{brand.brand_name}</h4>
                      <span
                        className={`text-[11px] font-semibold px-2 py-0.5 rounded border ${
                          brand.enabled
                            ? "text-emerald-400 bg-emerald-500/10 border-emerald-500/20"
                            : "text-slate-400 bg-slate-800/70 border-slate-700"
                        }`}
                      >
                        {brand.enabled ? "Enabled" : "Disabled"}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 mt-1">
                      Policy: Primary Approver • Pending: {brand.pending_request_count} • Last
                      delivery: {brand.last_notification_status || "None"}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => handleToggleEnabled(brand)}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors"
                    >
                      {brand.enabled ? "Disable" : "Enable"}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenEdit(brand)}
                      className="px-3 py-1.5 rounded-lg bg-brand-500/20 hover:bg-brand-500/30 text-brand-300 border border-brand-500/40 transition-colors inline-flex items-center gap-1.5"
                    >
                      <UserCheck className="w-3.5 h-3.5" />
                      {brand.primary_approver ? "Change Primary Approver" : "Configure Approver"}
                    </button>
                    {brand.primary_approver && (
                      <button
                        type="button"
                        onClick={() => handleTestNotification(brand)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30 transition-colors inline-flex items-center gap-1.5"
                      >
                        <Bell className="w-3.5 h-3.5" />
                        Test Mock Notification
                      </button>
                    )}
                  </div>
                </div>

                {brand.primary_approver ? (
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs pt-2 border-t border-slate-800/70">
                    <div>
                      <span className="text-slate-500 block">Primary Approver</span>
                      <span className="text-slate-200 font-medium">
                        {brand.primary_approver.display_name}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Masked Phone</span>
                      <span className="text-slate-200 font-mono">
                        {brand.primary_approver.phone_masked}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Verification State</span>
                      <span
                        className={`font-medium ${
                          brand.primary_approver.phone_verified
                            ? "text-emerald-400"
                            : "text-amber-300"
                        }`}
                      >
                        {brand.primary_approver.phone_verified ? "Verified" : "Unverified"}
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-amber-300/90 pt-2 border-t border-slate-800/70">
                    No primary approver configured for this brand.
                  </p>
                )}
              </div>
            ))
          )}
        </div>
      ) : activeTab === "pending" ? (
        <div className="space-y-2.5 text-xs">
          {pendingRequests.length === 0 ? (
            <p className="text-slate-400 py-2">No pending WhatsApp approval requests.</p>
          ) : (
            pendingRequests.map((req) => (
              <div
                key={req.id}
                className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-slate-300">Post: {req.post_id}</span>
                  <span className="text-amber-300 font-semibold uppercase">{req.status}</span>
                </div>
                <p className="text-slate-400">
                  Delivery: {req.delivery_status} • Expires: {new Date(req.expires_at).toLocaleString()}
                </p>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="space-y-2 text-xs">
          {events.length === 0 ? (
            <p className="text-slate-400 py-2">No approval audit events recorded yet.</p>
          ) : (
            events.map((ev) => (
              <div
                key={ev.id}
                className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <span className="font-semibold text-slate-200 uppercase">{ev.action}</span>
                  <span className="text-slate-400 ml-2 font-mono">Post: {ev.post_id}</span>
                </div>
                <span className="text-slate-500">
                  {new Date(ev.event_timestamp).toLocaleString()}
                </span>
              </div>
            ))
          )}
        </div>
      )}

      {mockPreview && (
        <div className="p-4 rounded-2xl bg-slate-950 border border-emerald-500/30 space-y-2">
          <span className="text-[11px] font-semibold text-emerald-400 uppercase tracking-wide">
            Mock WhatsApp Outbox Preview
          </span>
          <pre className="text-xs text-slate-200 whitespace-pre-wrap font-sans">{mockPreview}</pre>
        </div>
      )}

      {editingBrand && (
        <form
          onSubmit={handleSaveApprover}
          className="p-4 rounded-2xl bg-slate-900/90 border border-brand-500/40 space-y-3 text-xs"
        >
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-semibold text-slate-100">
              {editingBrand.primary_approver ? "Change" : "Configure"} Primary Approver —{" "}
              {editingBrand.brand_name}
            </h4>
            <button
              type="button"
              onClick={() => setEditingBrand(null)}
              className="text-slate-400 hover:text-slate-200"
            >
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1 block">
              <span className="text-slate-400">Approver Display Name</span>
              <input
                type="text"
                required
                value={approverName}
                onChange={(e) => setApproverName(e.target.value)}
                placeholder="e.g. Priya Sharma"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </label>
            <label className="space-y-1 block">
              <span className="text-slate-400">WhatsApp Number (E.164)</span>
              <input
                type="text"
                required
                value={approverPhone}
                onChange={(e) => setApproverPhone(e.target.value)}
                placeholder="+919876543210"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono"
              />
            </label>
          </div>
          <label className="inline-flex items-center gap-2 text-slate-300">
            <input
              type="checkbox"
              checked={phoneVerified}
              onChange={(e) => setPhoneVerified(e.target.checked)}
              className="rounded border-slate-600"
            />
            Mark phone number as verified (local mock test)
          </label>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-brand-500 hover:bg-brand-600 text-white font-semibold disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save Primary Approver"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
