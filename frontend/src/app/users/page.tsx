"use client";

import { useCallback, useEffect, useState } from "react";
import { Shield, UserPlus, Users, XCircle, CheckCircle2 } from "lucide-react";
import { Header } from "@/components/Header";
import { useAuth } from "@/components/AuthContext";
import {
  BrandApprovalOverview,
  inviteUserAccount,
  listBrandApprovals,
  listManagedUsers,
  updateUserAccountStatus,
  upsertUserBrandMembership,
  UserWithMemberships,
} from "@/lib/api";

export default function UsersPage() {
  const { isOwner, isAnyBrandAdmin } = useAuth();
  const [users, setUsers] = useState<UserWithMemberships[]>([]);
  const [brands, setBrands] = useState<BrandApprovalOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteBrandId, setInviteBrandId] = useState("");
  const [inviteRole, setInviteRole] = useState("brand_manager");
  const [inviting, setInviting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [uData, bData] = await Promise.all([listManagedUsers(), listBrandApprovals()]);
      setUsers(uData);
      setBrands(bData);
      if (!inviteBrandId && bData.length > 0) {
        setInviteBrandId(bData[0].brand_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users.");
    } finally {
      setLoading(false);
    }
  }, [inviteBrandId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await inviteUserAccount({
        email: inviteEmail.trim(),
        full_name: inviteName.trim(),
        brand_assignments: inviteBrandId ? [{ brand_id: inviteBrandId, role: inviteRole }] : [],
      });
      setInviteEmail("");
      setInviteName("");
      setNotice(
        res.invite_token
          ? `Invited ${res.email} (dev token: ${res.invite_token})`
          : `Invited ${res.email} (${res.memberships_created} brand assignment).`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to invite user.");
    } finally {
      setInviting(false);
    }
  };

  const handleToggleActive = async (u: UserWithMemberships) => {
    setError(null);
    setNotice(null);
    try {
      await updateUserAccountStatus(u.id, { is_active: !u.is_active });
      setNotice(`Updated status for ${u.email}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user status.");
    }
  };

  const handleAssignRole = async (userId: string, brandId: string, role: string) => {
    setError(null);
    setNotice(null);
    try {
      await upsertUserBrandMembership(userId, brandId, role);
      setNotice("Updated brand membership.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update membership.");
    }
  };

  return (
    <div className="flex-1 flex flex-col">
      <Header
        title="Team & Brand Roles"
        subtitle="Manage multi-brand user invitations, role assignments, and account status"
      />
      <main className="flex-1 p-6 lg:p-8 max-w-5xl w-full mx-auto space-y-6">
        {!isAnyBrandAdmin && (
          <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-center gap-2">
            <Shield className="w-4 h-4 shrink-0" />
            <span>Only Owners and Brand Admins can invite or manage team members.</span>
          </div>
        )}

        {error && (
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
            <XCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {notice && (
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{notice}</span>
          </div>
        )}

        {isAnyBrandAdmin && (
          <form
            onSubmit={handleInvite}
            className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-4 text-xs"
          >
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
              <UserPlus className="w-4 h-4 text-brand-400" />
              <span>Invite Team Member</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <input
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="teammate@company.com"
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
              <input
                type="text"
                required
                value={inviteName}
                onChange={(e) => setInviteName(e.target.value)}
                placeholder="Full Name"
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
              <select
                value={inviteBrandId}
                onChange={(e) => setInviteBrandId(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                {brands.map((b) => (
                  <option key={b.brand_id} value={b.brand_id}>
                    {b.brand_name}
                  </option>
                ))}
              </select>
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="admin">Admin</option>
                <option value="brand_manager">Brand Manager</option>
                <option value="viewer">Viewer</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={inviting}
              className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-500 text-white font-semibold disabled:opacity-50"
            >
              {inviting ? "Inviting..." : "Send Invitation"}
            </button>
          </form>
        )}

        <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            <Users className="w-4 h-4 text-emerald-400" />
            <span>Users ({users.length})</span>
          </div>
          {loading ? (
            <p className="text-xs text-slate-400">Loading users...</p>
          ) : (
            <div className="space-y-3 text-xs">
              {users.map((u) => (
                <div
                  key={u.id}
                  className="p-4 rounded-2xl bg-slate-900/60 border border-slate-800 flex flex-wrap items-center justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-100">{u.full_name}</span>
                      <span className="text-slate-400">{u.email}</span>
                      <span className="px-2 py-0.5 rounded bg-brand-500/10 border border-brand-500/30 text-brand-300 uppercase text-[10px]">
                        {u.global_role}
                      </span>
                      {!u.is_active && (
                        <span className="px-2 py-0.5 rounded bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[10px]">
                          Disabled
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {u.memberships.map((m) => (
                        <span
                          key={m.id}
                          className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700"
                        >
                          {m.brand_name || m.brand_id}: {m.role}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {isAnyBrandAdmin && brands.length > 0 && u.global_role !== "owner" && (
                      <select
                        defaultValue=""
                        onChange={(e) => {
                          if (e.target.value) {
                            const [bId, role] = e.target.value.split(":");
                            void handleAssignRole(u.id, bId, role);
                            e.target.value = "";
                          }
                        }}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
                      >
                        <option value="">Assign Brand Role...</option>
                        {brands.map((b) => (
                          <optgroup key={b.brand_id} label={b.brand_name}>
                            <option value={`${b.brand_id}:admin`}>{b.brand_name} — Admin</option>
                            <option value={`${b.brand_id}:brand_manager`}>
                              {b.brand_name} — Brand Manager
                            </option>
                            <option value={`${b.brand_id}:viewer`}>{b.brand_name} — Viewer</option>
                          </optgroup>
                        ))}
                      </select>
                    )}
                    {isOwner && u.global_role !== "owner" && (
                      <button
                        type="button"
                        onClick={() => handleToggleActive(u)}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
                      >
                        {u.is_active ? "Disable" : "Enable"}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
