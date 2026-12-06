import React from 'react';

interface DisclaimerProps {
  className?: string;
}

export const Disclaimer: React.FC<DisclaimerProps> = ({ className = '' }) => {
  return (
    <div
      role="note"
      className="sr-only"
      data-class={className}
    >
      <span>Educational analysis generated with AI assistance. Not investment advice.</span>
    </div>
  );
};

export default Disclaimer;
