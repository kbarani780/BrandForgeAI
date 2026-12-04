"use client";

import { useEffect, useState, useCallback, useTransition } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Filter,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { Header } from "@/components/Header";
import { StrategyCard } from "@/components/StrategyCard";
import { EmptyState } from "@/components/EmptyState";
import {
  listBrandStrategies,
  listIndustries,
  deleteBrandStrategy,
  ApiError,
} from "@/lib/api";
import { BrandStrategySummary } from "@/types";

const PAGE_SIZE = 9;

interface DeleteModalState {
  isOpen: boolean;
  strategyId: string;
  brandName: string;
  isDeleting: boolean;
  error: string | null;
}

export default function StrategiesHistoryPage() {
  const [strategies, setStrategies] = useState<BrandStrategySummary[]>([]);
  const [industries, setIndustries] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters and pagination state
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [selectedIndustry, setSelectedIndustry] = useState("");
  const [approvalFilter, setApprovalFilter] = useState<string>("all");
  const [sortOption, setSortOption] = useState("created_at:desc");

  // Deletion modal state
  const [deleteModal, setDeleteModal] = useState<DeleteModalState>({
    isOpen: false,
    strategyId: "",
    brandName: "",
    isDeleting: false,
    error: null,
  });

  // Debounce search term by 300ms
  useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch(searchTerm);
      setPage(0);
    }, 300);
    return () => clearTimeout(handler);
  }, [searchTerm]);

  // Load distinct industries once on mount
  useEffect(() => {
    listIndustries()
      .then((data) => setIndustries(data))
      .catch(() => {
        // non-blocking fallback
      });
  }, []);

  const fetchStrategies = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const [sort_by, sort_order] = sortOption.split(":") as [
        "created_at" | "critic_score",
        "asc" | "desc"
      ];

      let approved: boolean | undefined = undefined;
      if (approvalFilter === "true") approved = true;
      if (approvalFilter === "false") approved = false;

      const skip = page * PAGE_SIZE;
      const data = await listBrandStrategies({
        skip,
        limit: PAGE_SIZE + 1,
        search: debouncedSearch.trim() || undefined,
        industry: selectedIndustry.trim() || undefined,
        approved,
        sort_by,
        sort_order,
      });

      if (data.length > PAGE_SIZE) {
        setHasMore(true);
        setStrategies(data.slice(0, PAGE_SIZE));
      } else {
        setHasMore(false);
        setStrategies(data);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to retrieve brand strategies.");
      }
      setStrategies([]);
    } finally {
      setLoading(false);
    }
  }, [page, debouncedSearch, selectedIndustry, approvalFilter, sortOption]);

  useEffect(() => {
    fetchStrategies();
  }, [fetchStrategies]);

  const handleClearFilters = () => {
    setSearchTerm("");
    setDebouncedSearch("");
    setSelectedIndustry("");
    setApprovalFilter("all");
    setSortOption("created_at:desc");
    setPage(0);
  };

  const isFiltered =
    Boolean(debouncedSearch.trim()) ||
    Boolean(selectedIndustry) ||
    approvalFilter !== "all" ||
    sortOption !== "created_at:desc";

  // Prompt confirmation modal before deletion
  const promptDelete = (strategyId: string, brandName: string) => {
    setDeleteModal({
      isOpen: true,
      strategyId,
      brandName,
      isDeleting: false,
      error: null,
    });
  };

  const confirmDelete = async () => {
    if (!deleteModal.strategyId || deleteModal.isDeleting) return;

    setDeleteModal((prev) => ({ ...prev, isDeleting: true, error: null }));
    try {
      await deleteBrandStrategy(deleteModal.strategyId);
      setDeleteModal({
        isOpen: false,
        strategyId: "",
        brandName: "",
        isDeleting: false,
        error: null,
      });
      // Refresh list
      fetchStrategies();
      // Also refresh industries list in case the deleted was the last one
      listIndustries().then(setIndustries).catch(() => {});
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Failed to delete strategy.";
      setDeleteModal((prev) => ({ ...prev, isDeleting: false, error: msg }));
    }
  };

  return (
    <div className="flex-1 flex flex-col min-h-screen">
      <Header
        title="Strategy History"
        subtitle="Search, filter, and manage all synthesized brand strategies"
      />

      <main className="p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto space-y-6">
        {/* Top Navigation & Action */}
        <div className="flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Dashboard
          </Link>

          <Link
            href="/create"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-gradient-to-r from-brand-600 to-accent-purple hover:from-brand-500 hover:to-accent-purple/90 text-white text-xs font-semibold shadow-sm transition-all"
          >
            <Plus className="w-3.5 h-3.5" />
            Create Strategy
          </Link>
        </div>

        {/* Filter and Search Controls Bar */}
        <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 space-y-3 shadow-sm">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {/* Search Input */}
            <div className="relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search brand names..."
                className="w-full pl-10 pr-8 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors"
              />
              {searchTerm && (
                <button
                  type="button"
                  onClick={() => setSearchTerm("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {/* Industry Filter Dropdown */}
            <div className="relative">
              <select
                value={selectedIndustry}
                onChange={(e) => {
                  setSelectedIndustry(e.target.value);
                  setPage(0);
                }}
                className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors appearance-none cursor-pointer"
              >
                <option value="">All Industries</option>
                {industries.map((ind) => (
                  <option key={ind} value={ind}>
                    {ind}
                  </option>
                ))}
              </select>
            </div>

            {/* Approval Filter Dropdown */}
            <div className="relative">
              <select
                value={approvalFilter}
                onChange={(e) => {
                  setApprovalFilter(e.target.value);
                  setPage(0);
                }}
                className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors appearance-none cursor-pointer"
              >
                <option value="all">All Approval Statuses</option>
                <option value="true">Approved by Critic</option>
                <option value="false">Revisions Recommended</option>
              </select>
            </div>

            {/* Sort Dropdown */}
            <div className="relative">
              <select
                value={sortOption}
                onChange={(e) => {
                  setSortOption(e.target.value);
                  setPage(0);
                }}
                className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-brand-500 transition-colors appearance-none cursor-pointer"
              >
                <option value="created_at:desc">Newest First</option>
                <option value="created_at:asc">Oldest First</option>
                <option value="critic_score:desc">Highest Quality Score</option>
                <option value="critic_score:asc">Lowest Quality Score</option>
              </select>
            </div>
          </div>

          {/* Active Filter Indicators & Reset Action */}
          {isFiltered && (
            <div className="flex items-center justify-between pt-2 border-t border-slate-800/80 text-xs text-slate-400">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[11px] font-medium text-slate-400">Filters active:</span>
                {debouncedSearch && (
                  <span className="px-2 py-0.5 rounded bg-brand-500/10 text-brand-300 border border-brand-500/20 text-[11px]">
                    Brand: &ldquo;{debouncedSearch}&rdquo;
                  </span>
                )}
                {selectedIndustry && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[11px]">
                    Industry: {selectedIndustry}
                  </span>
                )}
                {approvalFilter !== "all" && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[11px]">
                    Status: {approvalFilter === "true" ? "Approved" : "Revisions"}
                  </span>
                )}
                {sortOption !== "created_at:desc" && (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[11px]">
                    Sort: {sortOption.replace(":", " ")}
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={handleClearFilters}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-brand-400 hover:text-brand-300 transition-colors shrink-0"
              >
                <RotateCcw className="w-3 h-3" />
                Clear Filters
              </button>
            </div>
          )}
        </div>

        {/* Loading State */}
        {loading && (
          <div className="p-16 rounded-3xl bg-[#0d1322] border border-slate-800 text-center space-y-4">
            <div className="w-10 h-10 border-2 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-slate-200">
                Loading Brand Strategies...
              </h3>
              <p className="text-xs text-slate-400">
                Retrieving records from the database.
              </p>
            </div>
          </div>
        )}

        {/* Error State */}
        {!loading && error && (
          <div className="p-10 rounded-3xl bg-red-950/20 border border-red-500/30 text-center space-y-4">
            <div className="w-12 h-12 rounded-2xl bg-red-500/10 border border-red-500/20 flex items-center justify-center mx-auto text-red-400">
              <XCircle className="w-6 h-6" />
            </div>
            <div className="max-w-md mx-auto space-y-1">
              <h3 className="text-base font-semibold text-red-200">
                Failed to Load Strategy History
              </h3>
              <p className="text-xs text-red-300/80 leading-relaxed">
                {error}
              </p>
            </div>
            <button
              onClick={fetchStrategies}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-red-900/60 hover:bg-red-900 text-xs font-medium text-red-200 border border-red-700/50 transition-colors"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Retry Request
            </button>
          </div>
        )}

        {/* Empty State when no strategies match active filters */}
        {!loading && !error && strategies.length === 0 && isFiltered && (
          <div className="py-16 px-6 text-center rounded-2xl bg-[#0d1322]/50 border border-dashed border-slate-800 flex flex-col items-center justify-center">
            <div className="w-12 h-12 rounded-2xl bg-slate-800/80 flex items-center justify-center text-slate-400 mb-3">
              <Filter className="w-6 h-6" />
            </div>
            <h3 className="text-base font-semibold text-slate-100 mb-1">
              No Matching Strategies Found
            </h3>
            <p className="text-xs text-slate-400 max-w-sm mb-5 leading-relaxed">
              No saved strategies matched your current search and filter criteria. Try adjusting or clearing your filters.
            </p>
            <button
              onClick={handleClearFilters}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset All Filters
            </button>
          </div>
        )}

        {/* Empty State when database has 0 records */}
        {!loading && !error && strategies.length === 0 && !isFiltered && (
          <EmptyState
            title="No Saved Brand Strategies Found"
            description="You haven't generated any brand strategies yet. Launch the autonomous agent swarm to create your first comprehensive strategy."
            actionText="Create First Strategy"
            actionHref="/create"
          />
        )}

        {/* Populated Grid of Strategy Cards */}
        {!loading && !error && strategies.length > 0 && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {strategies.map((strategy) => (
                <StrategyCard
                  key={strategy.strategy_id}
                  strategy={strategy}
                  onDelete={promptDelete}
                />
              ))}
            </div>

            {/* Pagination Controls */}
            <div className="p-4 rounded-2xl bg-[#0d1322] border border-slate-800 flex items-center justify-between text-xs text-slate-400">
              <div>
                Showing Page <span className="text-slate-200 font-semibold">{page + 1}</span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  disabled={page === 0}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:text-white disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  Previous
                </button>
                <button
                  onClick={() => setPage((p) => p + 1)}
                  disabled={!hasMore}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:text-white disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  Next
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Confirmation Dialog Modal for Deletion */}
      {deleteModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-in fade-in duration-150">
          <div
            className="w-full max-w-md p-6 rounded-3xl bg-[#0d1322] border border-slate-800 shadow-2xl space-y-5"
            role="dialog"
            aria-modal="true"
          >
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-2xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center text-rose-400 shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-semibold text-white">
                  Delete Brand Strategy?
                </h3>
                <p className="text-xs text-slate-400 leading-relaxed">
                  Are you sure you want to permanently delete{" "}
                  <strong className="text-slate-200">
                    &ldquo;{deleteModal.brandName}&rdquo;
                  </strong>
                  ? All synthesized specialist deliverables and quality reviews will be removed from the database.
                </p>
              </div>
            </div>

            {deleteModal.error && (
              <div className="p-3 rounded-xl bg-red-950/40 border border-red-500/30 text-xs text-red-300 flex items-center gap-2">
                <XCircle className="w-4 h-4 shrink-0" />
                <span>{deleteModal.error}</span>
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                disabled={deleteModal.isDeleting}
                onClick={() =>
                  setDeleteModal({
                    isOpen: false,
                    strategyId: "",
                    brandName: "",
                    isDeleting: false,
                    error: null,
                  })
                }
                className="px-4 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteModal.isDeleting}
                onClick={confirmDelete}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white shadow-md shadow-rose-600/20 transition-all disabled:opacity-50"
              >
                {deleteModal.isDeleting ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Deleting...
                  </>
                ) : (
                  <>
                    <Trash2 className="w-3.5 h-3.5" />
                    Confirm Delete
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
