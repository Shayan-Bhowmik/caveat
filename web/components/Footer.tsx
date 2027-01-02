import { HELPERS } from "@/lib/crew";
import { PAGES, REPO } from "@/lib/pages";
import { Logo } from "./Logo";
import { PageLink } from "./PageLink";

export function Footer() {
  return (
    <footer>
      <div className="group">
        <div>
          {HELPERS.map(({ id }) => (
            <img key={id} src={`/crew/${id}.webp`} alt="" loading="lazy" />
          ))}
        </div>
        <p>One change. Five helpers looking at it.</p>
      </div>
      <div>
        <h2>Pages</h2>
        <ul>
          {PAGES.map(({ path, name }) => (
            <li key={path}>
              <PageLink href={path}>{name}</PageLink>
            </li>
          ))}
        </ul>
      </div>
      <div className="plants">
        <img className="hill" src="/crew/hill.webp" alt="" loading="lazy" />
        <h2>Project</h2>
        <ul>
          <li>
            <a href={REPO}>GitHub</a>
          </li>
          <li>
            <PageLink href="/r/sample">Sample report</PageLink>
          </li>
          <li>
            <a href="https://pypi.org/project/caveat/">PyPI</a>
          </li>
        </ul>
      </div>
      <div className="last">
        <span>Apache 2.0 licence</span>
        <Logo />
        <span>An open-source project by Shayan Bhowmik</span>
      </div>
    </footer>
  );
}
