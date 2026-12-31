import { useState } from 'react';
import { SAAS_SIGNATURES } from '../data/signatures';
import type { VendorCategory } from '../types/scanner';

const GROUPS: readonly { title: string; categories: VendorCategory[] }[] = [
  { title: 'Email', categories: ['email_suite', 'email_hosting'] },
  { title: 'Email filtering and forwarding', categories: ['email_security', 'email_forwarding'] },
  { title: 'Who holds your domain, if you have one', categories: ['dns_hosting'] },
  { title: 'Services that send email for you', categories: ['email_delivery'] },
  { title: 'Other apps', categories: ['business_app'] },
];

interface AnswersFormProps {
  onMake: (businessName: string, vendorIds: string[]) => void;
}

/** For a business with no domain to scan: the owner says which services they use. */
export function AnswersForm({ onMake }: AnswersFormProps) {
  const [name, setName] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  const [problem, setProblem] = useState('');
  const [ready, setReady] = useState('');

  return (
    <details className="rounded border border-line bg-white p-3">
      <summary className="cursor-pointer text-lg font-bold">No domain, or uses Gmail</summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setReady('');
          if (!name.trim()) return setProblem('Enter the business name.');
          if (chosen.length === 0) return setProblem('Tick at least one service.');
          setProblem('');
          onMake(name.trim(), chosen);
          setReady(`The brief for ${name.trim()} is ready.`);
        }}
        noValidate
      >
        <label className="mt-3 block font-semibold">
          Business name
          <input
            type="text"
            required
            maxLength={80}
            value={name}
            onChange={(event) => setName(event.target.value)}
            className="mt-1 block w-full rounded border border-control bg-white px-3 py-2 font-normal"
          />
        </label>
        <p className="mt-3 leading-snug">Tick the services the business uses.</p>
        {GROUPS.map(({ title, categories }) => (
          <details key={title} className="mt-2">
            <summary className="cursor-pointer font-semibold">{title}</summary>
            <fieldset className="mt-1 pl-4">
              <legend className="sr-only">{title}</legend>
              {SAAS_SIGNATURES.filter(({ category }) => categories.includes(category)).map(
                (signature) => (
                  <label key={signature.id} className="flex items-baseline gap-2 py-1">
                    <input
                      type="checkbox"
                      className="size-4 shrink-0 accent-navy"
                      checked={chosen.includes(signature.id)}
                      onChange={(event) =>
                        setChosen(
                          event.target.checked
                            ? [...chosen, signature.id]
                            : chosen.filter((id) => id !== signature.id),
                        )
                      }
                    />
                    {signature.name}
                  </label>
                ),
              )}
            </fieldset>
          </details>
        ))}
        <p role="alert" className="mt-2 font-semibold text-urgent empty:hidden">
          {problem}
        </p>
        <button
          type="submit"
          className="mt-3 w-full rounded border border-navy bg-navy px-5 py-2 font-bold text-white hover:bg-navy-dark"
        >
          Make brief from answers
        </button>
        <p role="status" className="mt-2 font-semibold [overflow-wrap:anywhere] empty:mt-0">
          {ready}
        </p>
      </form>
    </details>
  );
}
