const ProjectLink = ({project_url}) => {
  return (
    <a
      href={project_url}
      target="_blank"
      rel="noopener noreferrer"
      className="mt-2 inline-flex items-center gap-1 rounded-full border border-[var(--color-border-default)] bg-[var(--color-component-surface-muted)] px-3 py-1 text-sm text-[var(--color-foreground-primary)] transition-colors hover:border-[var(--color-border-neutral-default)] hover:bg-[var(--color-component-surface-subtle)]"
    >
      <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="lucide lucide-play preview-icon"><path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"/></svg>
      Project
      <span aria-hidden="true">↗</span>
    </a>
  )
}

export default ProjectLink