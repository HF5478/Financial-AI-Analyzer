import React from 'react';
import { AlertCircle } from 'lucide-react';

interface DisclaimerProps {
  className?: string;
}

export const Disclaimer: React.FC<DisclaimerProps> = ({ className = '' }) => {
  return (
    <div
      role="note"
      className={`flex items-center gap-2 px-3 py-2 text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md shadow-sm ${className}`}
    >
      <AlertCircle className="w-4 h-4 text-amber-600 flex-shrink-0" />
      <span>Educational analysis generated with AI assistance. Not investment advice.</span>
    </div>
  );
};

export default Disclaimer;
