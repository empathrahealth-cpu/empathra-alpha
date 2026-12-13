import { LucideIcon } from 'lucide-react';

interface HealthcareKPICardProps {
  title: string;
  value: string;
  icon: LucideIcon;
  iconBgColor: string;
  iconColor: string;
  trend?: string;
  trendUp?: boolean;
}

export function HealthcareKPICard({ 
  title, 
  value, 
  icon: Icon, 
  iconBgColor, 
  iconColor,
  trend,
  trendUp 
}: HealthcareKPICardProps) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-6 hover:shadow-md hover:shadow-gray-100 transition-all">
      <div className="flex items-start justify-between mb-4">
        <div className={`p-3 ${iconBgColor} rounded-xl`}>
          <Icon className={`w-6 h-6 ${iconColor}`} />
        </div>
        {trend && (
          <span className={`text-xs font-medium px-2 py-1 rounded-full ${
            trendUp ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-700'
          }`}>
            {trend}
          </span>
        )}
      </div>
      <div>
        <p className="text-sm text-gray-500 mb-1">{title}</p>
        <h3 className="text-3xl font-semibold text-gray-900">{value}</h3>
      </div>
    </div>
  );
}
