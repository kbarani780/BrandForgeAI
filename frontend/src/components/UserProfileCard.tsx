"use client";

import { UserCheck, Shield } from "lucide-react";
import { useAuth } from "@/components/AuthContext";

export function UserProfileCard() {
  const { user, memberships, signOut } = useAuth();
  if (!user) return null;

  return (
    <div className="p-6 rounded-3xl bg-[#0d1322] border border-slate-800/80 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-800">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-brand-500/10 border border-brand-500/20 flex items-center justify-center text-brand-400">
            <UserCheck className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-100">Account & Active Session</h3>
            <p className="text-xs text-slate-400">
              HttpOnly JWT + rotating refresh session protection
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void signOut()}
          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-medium"
        >
          Sign Out
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
        <div>
          <span className="text-slate-500 block">Signed-In User</span>
          <span className="text-slate-200 font-semibold">{user.full_name}</span>
          <span className="text-slate-400 block">{user.email}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Global Role</span>
          <span className="inline-flex items-center gap-1 mt-1 px-2 py-0.5 rounded bg-brand-500/10 border border-brand-500/30 text-brand-300 uppercase text-[11px] font-semibold">
            <Shield className="w-3 h-3" />
            {user.global_role}
          </span>
        </div>
        <div>
          <span className="text-slate-500 block">Email Verification</span>
          <span
            className={`font-medium mt-1 block ${
              user.email_verified ? "text-emerald-400" : "text-amber-300"
            }`}
          >
            {user.email_verified ? "Verified" : "Pending Verification"}
          </span>
        </div>
      </div>

      {memberships.length > 0 && (
        <div className="pt-3 border-t border-slate-800/70 text-xs space-y-1.5">
          <span className="text-slate-500 block">Assigned Brand Memberships</span>
          <div className="flex flex-wrap gap-2">
            {memberships.map((m) => (
              <span
                key={m.id}
                className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-slate-300"
              >
                {m.brand_name || m.brand_id}: <strong className="text-slate-100">{m.role}</strong>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
