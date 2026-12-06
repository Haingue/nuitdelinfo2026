const RepositoryLink = ({repository_name}) => {
  const repository_url = repository_name?.startsWith('http')
          ? repository_name
          : `https://github.com/${repository_name}`
  return (
    <a
      href={repository_url}
      target="_blank"
      rel="noopener noreferrer"
      className="mt-2 inline-flex items-center gap-1 rounded-full border border-[var(--color-border-default)] bg-[var(--color-component-surface-muted)] px-3 py-1 text-sm text-[var(--color-foreground-primary)] transition-colors hover:border-[var(--color-border-neutral-default)] hover:bg-[var(--color-component-surface-subtle)]"
    >
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="24"
        height="24"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        class="lucide lucide-folder-git-2 preview-icon"
      >
        <path d="M18 19a5 5 0 0 1-5-5v8" />
        <path d="M9 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H20a2 2 0 0 1 2 2v5" />
        <circle cx="13" cy="12" r="2" />
        <circle cx="20" cy="19" r="2" />
      </svg>
      {repository_name}
      <span aria-hidden="true">↗</span>
    </a>
  )
}

export default RepositoryLink