import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { SAAS_SIGNATURES } from '../data/signatures';
import type { VendorCategory } from '../types/scanner';
import { SeeResults } from './SeeResults';
import { buttonClass, INPUT, PANEL, PANEL_TITLE } from './styles';

const CATEGORIES: readonly { title: string; categories: VendorCategory[] }[] = [
  { title: 'Email', categories: ['email_suite', 'email_hosting'] },
  { title: 'Email filtering and forwarding', categories: ['email_security', 'email_forwarding'] },
  { title: 'Website', categories: ['web_hosting'] },
  { title: 'Who holds your domain, if you have one', categories: ['dns_hosting'] },
  { title: 'Services that send email for you', categories: ['email_delivery'] },
  { title: 'Other apps', categories: ['business_app'] },
];

const GROUPS = CATEGORIES.map(({ title, categories }) => ({
  title,
  services: SAAS_SIGNATURES.filter(({ category }) => categories.includes(category)),
}));

const PROBLEMS = {
  name: 'Enter the business name.',
  services: 'Tick at least one service.',
} as const;

const ERROR = 'mt-2 font-semibold text-urgent empty:hidden';

interface AnswersFormProps {
  onMake: (businessName: string, vendorIds: string[]) => void;
}

/** For a business with no domain to scan: the owner says which services they use. */
export function AnswersForm({ onMake }: AnswersFormProps) {
  const [name, setName] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  /** The field at fault, if the last try to make a brief found one. */
  const [problem, setProblem] = useState<keyof typeof PROBLEMS | null>(null);
  /** Says the brief is made. Emptied as soon as the answers change. */
  const [ready, setReady] = useState('');
  const nameField = useRef<HTMLInputElement>(null);
  /** The first tick box, in the group that starts open. */
  const firstService = useRef<HTMLInputElement>(null);

  // Rendered first, so the field is already marked and described when the focus reaches it.
  const reject = (field: keyof typeof PROBLEMS) => {
    flushSync(() => setProblem(field));
    if (field === 'name') return nameField.current?.focus();
    const group = firstService.current?.closest('details');
    if (group) group.open = true;
    firstService.current?.focus();
  };

  const fault = (field: keyof typeof PROBLEMS) =>
    problem === field && {
      'aria-invalid': true,
      'aria-describedby': `answers-${field}-problem`,
    };

  return (
    <details className={PANEL}>
      <summary className={PANEL_TITLE}>
        No domain, or uses Gmail
        <span className="block text-base font-normal">
          Make a brief by ticking the services they use
        </span>
      </summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setReady('');
          if (!name.trim()) return reject('name');
          if (chosen.length === 0) return reject('services');
          setProblem(null);
          onMake(name.trim(), chosen);
          setReady(`The brief for ${name.trim()} is ready.`);
        }}
        noValidate
      >
        <label className="mt-3 block font-semibold">
          Business name
          <input
            ref={nameField}
            type="text"
            required
            maxLength={80}
            value={name}
            onChange={(event) => {
              setName(event.target.value);
              setReady('');
              if (problem === 'name') setProblem(null);
            }}
            {...fault('name')}
            className={INPUT}
          />
        </label>
        <p id="answers-name-problem" role="alert" className={ERROR}>
          {problem === 'name' && PROBLEMS.name}
        </p>
        <p className="mt-3 leading-snug">Tick the services the business uses.</p>
        <p id="answers-services-problem" role="alert" className={ERROR}>
          {problem === 'services' && PROBLEMS.services}
        </p>
        {GROUPS.map(({ title, services }, group) => {
          const ticked = services.filter(({ id }) => chosen.includes(id)).length;
          return (
            <details key={title} open={group === 0} className="mt-2">
              <summary className="cursor-pointer py-0.5 font-semibold">
                {title}
                {ticked > 0 && <span className="font-normal"> ({ticked} ticked)</span>}
              </summary>
              <fieldset className="mt-1 pl-4">
                <legend className="sr-only">{title}</legend>
                {services.map((signature, index) => {
                  const isFirst = group === 0 && index === 0;
                  return (
                    <label key={signature.id} className="flex items-start gap-2 py-1">
                      <input
                        ref={isFirst ? firstService : undefined}
                        type="checkbox"
                        className="mt-[0.1875rem] size-4 shrink-0 accent-navy"
                        {...(isFirst && fault('services'))}
                        checked={chosen.includes(signature.id)}
                        onChange={(event) => {
                          setChosen(
                            event.target.checked
                              ? [...chosen, signature.id]
                              : chosen.filter((id) => id !== signature.id),
                          );
                          setReady('');
                          if (problem === 'services') setProblem(null);
                        }}
                      />
                      {signature.name}
                    </label>
                  );
                })}
              </fieldset>
            </details>
          );
        })}
        <button
          type="submit"
          className={`mt-3 w-full ${buttonClass(ready ? 'secondary' : 'primary', 'medium')}`}
        >
          Make brief from answers
        </button>
        <div className={`flex flex-wrap items-center gap-3 ${ready ? 'mt-2' : ''}`}>
          <p role="status" className="min-w-0 font-semibold [overflow-wrap:anywhere]">
            {ready}
          </p>
          {ready && <SeeResults />}
        </div>
      </form>
    </details>
  );
}
