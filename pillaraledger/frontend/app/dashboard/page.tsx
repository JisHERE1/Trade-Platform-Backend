"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

interface Client {
  id: number;
  name: string;
  email: string | null;
  status: "amber" | "red" | "green";
  unpaid_invoice_count: number;
  chases_sent: number;
  last_chase_sent: string | null;
}

interface Stats {
  to_chase: number;
  chases_sent: number;
  docs_received: number;
  unresponsive: number;
}

const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const STATUS_COLOURS: Record<string, string> = {
  amber: "bg-amber-400",
  red: "bg-red-500",
  green: "bg-green-500",
};

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function StatCard({
  value,
  label,
  colour,
}: {
  value: number;
  label: string;
  colour: string;
}) {
  return (
    <div className="bg-white border border-gray-100 rounded-xl p-5 shadow-sm">
      <div className={`text-3xl font-bold ${colour}`}>{value}</div>
      <div className="text-sm text-gray-500 mt-1">{label}</div>
    </div>
  );
}

function DashboardContent() {
  const searchParams = useSearchParams();
  const router = useRouter();

  const [userId, setUserId] = useState<string | null>(null);
  const [clients, setClients] = useState<Client[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [markingId, setMarkingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  // Resolve user_id from URL param → localStorage → redirect
  useEffect(() => {
    const urlId = searchParams.get("user_id");
    if (urlId) {
      localStorage.setItem("pl_user_id", urlId);
      setUserId(urlId);
      // Clean the query string without a full navigation
      window.history.replaceState({}, "", "/dashboard");
    } else {
      const stored = localStorage.getItem("pl_user_id");
      if (stored) {
        setUserId(stored);
      } else {
        router.replace("/");
      }
    }
  }, [searchParams, router]);

  const fetchAll = useCallback(
    async (id: string) => {
      setLoading(true);
      setNotice(null);
      try {
        const [clientsRes, statsRes] = await Promise.all([
          fetch(`${API_URL}/api/clients?user_id=${id}`),
          fetch(`${API_URL}/api/dashboard-stats?user_id=${id}`),
        ]);

        if (clientsRes.status === 401) {
          localStorage.removeItem("pl_user_id");
          router.replace("/");
          return;
        }

        if (!clientsRes.ok || !statsRes.ok) {
          throw new Error("Failed to load data from the server.");
        }

        const [clientsData, statsData] = await Promise.all([
          clientsRes.json(),
          statsRes.json(),
        ]);

        setClients(clientsData);
        setStats(statsData);
      } catch (err) {
        setNotice({
          type: "error",
          text: err instanceof Error ? err.message : "Unexpected error.",
        });
      } finally {
        setLoading(false);
      }
    },
    [router]
  );

  useEffect(() => {
    if (userId) fetchAll(userId);
  }, [userId, fetchAll]);

  const handleSendChases = async () => {
    if (!userId) return;
    setSending(true);
    setNotice(null);
    try {
      const res = await fetch(`${API_URL}/api/send-chases?user_id=${userId}`, {
        method: "POST",
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to send chases.");
      }
      const { sent, failed } = data;
      setNotice({
        type: "success",
        text:
          `Sent ${sent} chase email${sent !== 1 ? "s" : ""} successfully.` +
          (failed > 0 ? ` ${failed} failed — check the console for details.` : ""),
      });
      await fetchAll(userId);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to send chases.",
      });
    } finally {
      setSending(false);
    }
  };

  const handleMarkGreen = async (clientId: number) => {
    if (!userId) return;
    setMarkingId(clientId);
    try {
      const res = await fetch(
        `${API_URL}/api/client/${clientId}?user_id=${userId}`,
        { method: "PATCH" }
      );
      if (!res.ok) throw new Error("Failed to update client.");
      await fetchAll(userId);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Update failed.",
      });
    } finally {
      setMarkingId(null);
    }
  };

  const handleSignOut = () => {
    localStorage.removeItem("pl_user_id");
    router.replace("/");
  };

  if (!userId || loading) {
    return (
      <div className="min-h-screen bg-white flex items-center justify-center">
        <div className="text-gray-400 text-sm">Loading…</div>
      </div>
    );
  }

  const chaseable = clients.filter((c) => c.status !== "green" && c.chases_sent < 3);

  return (
    <main className="min-h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-white border-b border-gray-100 sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gray-900 flex items-center justify-center">
              <span className="text-white text-xs font-bold">PL</span>
            </div>
            <span className="font-bold text-gray-900">PillaraLedger</span>
          </div>
          <button
            onClick={handleSignOut}
            className="text-sm text-gray-400 hover:text-gray-700 transition-colors"
          >
            Sign out
          </button>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-6 py-8">
        {/* Notices */}
        {notice && (
          <div
            className={`mb-6 px-4 py-3 rounded-xl text-sm border ${
              notice.type === "success"
                ? "bg-green-50 border-green-100 text-green-700"
                : "bg-red-50 border-red-100 text-red-700"
            }`}
          >
            {notice.text}
          </div>
        )}

        {/* Metric cards */}
        {stats && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-8">
            <StatCard
              value={stats.to_chase}
              label="Clients to chase"
              colour="text-amber-500"
            />
            <StatCard
              value={stats.chases_sent}
              label="Chases sent"
              colour="text-gray-800"
            />
            <StatCard
              value={stats.docs_received}
              label="Docs received"
              colour="text-green-500"
            />
            <StatCard
              value={stats.unresponsive}
              label="Unresponsive"
              colour="text-red-500"
            />
          </div>
        )}

        {/* Client table */}
        <div className="bg-white border border-gray-100 rounded-2xl shadow-sm overflow-hidden">
          <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
            <h2 className="font-semibold text-gray-800">Clients</h2>
            <div className="flex items-center gap-3">
              <button
                onClick={() => userId && fetchAll(userId)}
                className="text-sm text-gray-400 hover:text-gray-600 transition-colors"
              >
                Refresh
              </button>
              <button
                onClick={handleSendChases}
                disabled={sending || chaseable.length === 0}
                className="bg-gray-900 hover:bg-gray-700 disabled:bg-gray-200 disabled:cursor-not-allowed text-white disabled:text-gray-400 text-sm font-medium px-4 py-2 rounded-lg transition-colors"
              >
                {sending ? "Sending…" : `Send chases (${chaseable.length})`}
              </button>
            </div>
          </div>

          {clients.length === 0 ? (
            <div className="px-6 py-16 text-center">
              <div className="text-gray-400 text-sm">
                No clients found. Make sure your Xero account has contacts with
                outstanding invoices and click Refresh.
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-50">
                    {[
                      "Client",
                      "Email",
                      "Status",
                      "Invoices",
                      "Chases sent",
                      "Last chase",
                      "",
                    ].map((h) => (
                      <th
                        key={h}
                        className="px-6 py-3 text-left text-xs font-medium text-gray-400 uppercase tracking-wide whitespace-nowrap"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {clients.map((client) => (
                    <tr
                      key={client.id}
                      className="hover:bg-gray-50 transition-colors"
                    >
                      <td className="px-6 py-4 font-medium text-gray-800 whitespace-nowrap">
                        {client.name}
                      </td>
                      <td className="px-6 py-4 text-gray-500">
                        {client.email || "—"}
                      </td>
                      <td className="px-6 py-4">
                        <span className="inline-flex items-center gap-2">
                          <span
                            className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                              STATUS_COLOURS[client.status] ?? "bg-gray-300"
                            }`}
                          />
                          <span className="text-gray-600 capitalize">
                            {client.status}
                          </span>
                        </span>
                      </td>
                      <td className="px-6 py-4 text-gray-500 text-center">
                        {client.unpaid_invoice_count}
                      </td>
                      <td className="px-6 py-4 text-gray-500 text-center">
                        {client.chases_sent}
                      </td>
                      <td className="px-6 py-4 text-gray-500 whitespace-nowrap">
                        {formatDate(client.last_chase_sent)}
                      </td>
                      <td className="px-6 py-4">
                        {client.status !== "green" && (
                          <button
                            onClick={() => handleMarkGreen(client.id)}
                            disabled={markingId === client.id}
                            title="Mark documents received"
                            className="group w-7 h-7 rounded-full border-2 border-gray-200 hover:border-green-500 hover:bg-green-50 flex items-center justify-center transition-colors disabled:opacity-50"
                          >
                            <svg
                              className="w-3.5 h-3.5 text-gray-300 group-hover:text-green-500 transition-colors"
                              fill="none"
                              stroke="currentColor"
                              viewBox="0 0 24 24"
                            >
                              <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                strokeWidth={2.5}
                                d="M5 13l4 4L19 7"
                              />
                            </svg>
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Legend */}
        <div className="mt-4 flex items-center gap-5 text-xs text-gray-400">
          {[
            { colour: "bg-amber-400", label: "Needs chasing" },
            { colour: "bg-red-500", label: "Unresponsive (2+ chases)" },
            { colour: "bg-green-500", label: "Documents received" },
          ].map(({ colour, label }) => (
            <span key={label} className="flex items-center gap-1.5">
              <span className={`w-2 h-2 rounded-full ${colour}`} />
              {label}
            </span>
          ))}
        </div>
      </div>
    </main>
  );
}

export default function DashboardPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-white flex items-center justify-center">
          <div className="text-gray-400 text-sm">Loading…</div>
        </div>
      }
    >
      <DashboardContent />
    </Suspense>
  );
}
