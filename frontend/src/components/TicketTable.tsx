import { Link } from "react-router-dom";
import type { TicketSummary } from "../types/ticket";
import { PriorityBadge, SLABadge, TicketStatusBadge } from "./StatusBadges";

interface TicketTableProps {
  tickets: TicketSummary[];
  showCompany?: boolean;
  emptyMessage?: string;
}

export function TicketTable({
  tickets,
  showCompany = true,
  emptyMessage = "No tickets match the current filters.",
}: TicketTableProps) {
  if (tickets.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
      <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
        <thead className="bg-slate-50">
          <tr>
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              Ticket
            </th>
            {showCompany && (
              <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
                Company
              </th>
            )}
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              Status
            </th>
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              Priority
            </th>
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              SLA
            </th>
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              Assignee
            </th>
            <th scope="col" className="px-4 py-3 font-semibold text-slate-700">
              Updated
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200 bg-white">
          {tickets.map((ticket) => (
            <tr key={ticket.id} className="hover:bg-slate-50/80">
              <td className="px-4 py-3">
                <Link
                  to={`/tickets/${ticket.id}`}
                  className="font-semibold text-blue-700 hover:underline"
                >
                  {ticket.ticket_number}
                </Link>
                <p className="text-slate-900 font-medium line-clamp-1 mt-0.5">
                  {ticket.title}
                </p>
              </td>
              {showCompany && (
                <td className="px-4 py-3 text-slate-700 whitespace-nowrap">
                  {ticket.company_name}
                </td>
              )}
              <td className="px-4 py-3 whitespace-nowrap">
                <TicketStatusBadge status={ticket.status} />
              </td>
              <td className="px-4 py-3 whitespace-nowrap">
                <PriorityBadge priority={ticket.priority} />
              </td>
              <td className="px-4 py-3 whitespace-nowrap">
                <SLABadge sla={ticket.sla_tracking} />
              </td>
              <td className="px-4 py-3 text-slate-700 whitespace-nowrap">
                {ticket.assigned_to_name ?? (
                  <span className="text-slate-400 italic">Unassigned</span>
                )}
              </td>
              <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                {new Date(ticket.updated_at).toLocaleString()}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
