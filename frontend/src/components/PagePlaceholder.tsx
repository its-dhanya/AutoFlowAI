type PagePlaceholderProps = {
  title: string;
  message: string;
};

function PagePlaceholder({ title, message }: PagePlaceholderProps) {
  return (
    <section className="page-placeholder">
      <span className="page-eyebrow">WORKSPACE</span>
      <h2>{title}</h2>
      <p>{message}</p>
    </section>
  );
}

export default PagePlaceholder;
