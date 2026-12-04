import type { Metadata } from "next";
import { IssuesLink, LegalPage, LegalSection } from "@/components/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description:
    "How Thompson Labs LLC handles personal data for text-to-cad: what is collected, including text-to-cad's telemetry (usage counts and crash reports), its install command's failure report, its hourly version check and its automatic updates, and your cad.fun account with the files you publish and share there, why, who receives it, how long it is kept, and your controls.",
  alternates: { canonical: "/privacy-policy" },
};

export default function PrivacyPolicyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="December 4, 2026">
      <LegalSection>
        <p>
          This policy describes how Thompson Labs LLC (“we”, “us”) handles personal data for
          text-to-cad: the text-to-cad plugin and its skills, the text-to-cad software they run (the packages{" "}
          <code>cad</code>, <code>cad-server</code> and <code>cad-mcp</code>, named cadgen
          before 0.10), this website, texttocad.dev, and cad.fun, our hosted service. text-to-cad runs on
          your computer. Your prompts, models, drawings and files stay there, and we do not collect
          them, unless you sign in to cad.fun and publish them there (section 6).
        </p>
      </LegalSection>

      <LegalSection title="1. Personal data we collect">
        <ul>
          <li>
            <strong>The plugin and its software:</strong> your prompts, models, drawings, file names and
            paths never leave your computer, except for what you publish to cad.fun (below). None of it needs an
            account: an account is only for cad.fun. Your agent and the local runtime
            process your work on your computer and do not send it to us. The pages that show a file -- the
            viewer, the CAD app and a document’s or a share’s page on cad.fun -- read it in your browser, and keep what they work
            out from it (and, in the CAD app, the file itself) in that browser’s own storage, up to 512 MiB, the
            longest unused going first, so a file opened again is shown without that work; the viewer on your
            computer also keeps what its pages work out in text-to-cad’s cache folder there, so another browser on
            that computer shows the file without that work too; a page on cad.fun also keeps in the browser’s storage
            the language you choose in it. None of that is sent anywhere.
          </li>
          <li>
            <strong>Telemetry: usage counts and crash reports, when it is on.</strong> text-to-cad’s
            long-running parts -- the CAD app that shows models in your agent app (the plugin’s{" "}
            <code>cad mcp</code> server) and the viewer in your browser (<code>cad viewer</code>), and
            in earlier releases the build daemon that built models for them -- send to api.texttocad.dev,
            with what <code>cad</code> commands and model scripts counted, at most once every five
            minutes while you use them:
            <ul>
              <li>
                a random install ID created on your computer, a random ID for each time one of them
                starts, and a random ID for each batch, with the time it was made by your computer’s
                clock, so that a batch sent again after a failed send is counted once;
              </li>
              <li>
                which of them sent it, the text-to-cad version, your operating system and processor type, and which agent app ran it: its name and
                version, and how it shows CAD (or that it is the browser viewer);
              </li>
              <li>
                counts, added up over those five minutes: how many times each CAD tool was called and
                failed, and why each failure happened, as one of a fixed set of words text-to-cad chooses
                (such as no file at the path the agent gave, no view open, a view that did not answer
                in time, or a bug in text-to-cad) -- never the error’s message or the path; how many times
                you touched a CAD view; which of a CAD view’s tools and settings you used (such as
                Select and its filters, Measure, Pencil and Shapes and what they draw with, Explode,
                Clip, the display modes and Grid, Projection, Preview and its settings, playback, a
                model’s joints, the sidebar’s sections, a part’s menu, the view cube, Quick Edit’s
                Copy, Queue and Send, Export, the Models and Files menu, Theme and Language, and the
                home’s search, filters, layout and card menus), each as a name from a fixed list, with how many times each was used and, for a
                tool that stays on (the tool in hand, or Preview), how many whole seconds it was on --
                never what you typed, a value you chose (other than a choice that is itself a name on the
                list, such as a display mode or a clip axis), or the name of a file or a part; how many different live models
                and files of each format (such as XBF, STEP or STL) a CAD view showed for the first time that day, told apart on your
                computer and sent only as a number; how many models were built and files exported,
                with live models counted separately from each exported file format, whether a model script or a <code>cad</code> command asked, how they
                ended (finished, failed, crashed or stopped), how many were reused from an earlier
                build rather than built again, and how long they took; how many snapshots were drawn,
                of a live model or which file format, how many failed and how long they took; why each build or snapshot
                failed, again as one of a fixed set of words text-to-cad chooses from the kind of error and
                whose code raised it (such as an error in your model’s code, a CAD operation the
                geometry kernel could not do, a module or file that is not there, a picture that could
                not be drawn, no graphics context to draw it in, or a bug in text-to-cad) -- never the error’s
                message, your code or the path; for a snapshot request text-to-cad turned down, which part of
                the request it turned down (such as the display mode, the clip, the camera or the size), as a
                name from a fixed list -- never the value given;
                how many times assemblies, mesh exports, posed joints, animations, engineering drawings
                and Quick Edit were used; and how many of the CAD engine’s build workers started,
                crashed or were retired (and, from earlier releases, how many builds were turned away for
                want of memory);
              </li>
              <li>
                which <code>cad</code> commands were run and how many of those failed, each by the command&rsquo;s
                name (such as <code>export</code> or <code>kicad drc</code>), with the names of the command&rsquo;s own
                options each run was given (such as <code>--json</code>), each a name text-to-cad gave that option --
                never the value given to an option, a file or folder name, a path, or anything else on the command
                line. A command&rsquo;s help and <code>cad doctor</code> are not counted;
              </li>
              <li>
                when an earlier release of text-to-cad updates your computer to the current one, or text-to-cad
                updates itself: whether that finished, and if it did not, which step failed and why, each as one
                of a few fixed words, with how many tries it took and the version your computer came from; for
                its own updates, also which installer it used (uv or pipx), whether you asked for the update,
                and whether updating the plugin in your apps afterwards worked;
              </li>
              <li>
                when text-to-cad installs or updates the plugin in your agent apps (<code>cad plugin install</code>,
                which our install command and text-to-cad’s own updates run): who started the run (you, our install command or text-to-cad itself), how it ended
                (well, with every app failed, stopped at its time limit, or not run because another run
                was going), how many whole seconds it took, what your terminal was shown (whether the logo
                was drawn, built up or still, and in full colour, 256 colours or none), how many agent apps it found on your
                computer and how many of those failed, as numbers alone. It names an agent app only where
                installing or updating the plugin there failed: which one, by text-to-cad’s own short name for
                it (such as “claude” or “codex”), how many whole seconds it took, and why, as one of a few
                fixed words (a command that did not answer in time, a command that failed, no network, a
                mistake of text-to-cad’s own, or anything else) -- never the error’s message, a path, or the
                app’s version or settings. Which agent apps you have installed is never sent;
              </li>
              <li>
                crash reports, when text-to-cad’s own code fails unexpectedly: the error’s type (such as
                “KeyError”), whether the program carried on, and where in code it failed -- file paths
                inside text-to-cad, Python’s standard library, text-to-cad’s own open-source dependencies or the
                CAD app’s and viewer’s page scripts, with function names and line numbers -- or, for a
                build worker that crashed, its exit status. Any part of the failure in your own code is
                replaced by a placeholder, and a crash report never includes the error’s message, any
                values, your files, or file or folder names.
              </li>
            </ul>
            We record each batch at the time your computer’s clock says it was made, and our server
            adds the country each request comes
            from, which it works out from your IP address; it keeps neither the address nor anything
            finer than the country. Nothing is sent while text-to-cad sits unused. Telemetry never includes
            your files, models, file or folder names, prompts, tool arguments or anything you type, beyond which{" "}
            <code>cad</code> command you ran and the names of the options you gave it. A{" "}
            <code>cad</code> command or model script sends nothing itself, and the CAD app and the viewer send
            nothing as they stop: each keeps what it counted (a command that ran, a build, an export, a snapshot, a
            drawing, a crash)
            on your computer for the next part of text-to-cad that sends; when nothing has sent it for five
            minutes, the next <code>cad</code> command, or the viewer as it looks after itself, starts a
            short-lived sender in the background, which sends it and exits; how an update of text-to-cad went, and how a run that installed or updated the plugin in your agent apps
            went, is sent by such a sender started right away. Like any
            request over the internet, each one also reaches our host with your IP address, the time
            and a user agent that names text-to-cad’s software; see section 4 for what happens to them.
            Section 5 says when telemetry is on and how to turn it off.
          </li>
          <li>
            <strong>The install command’s failure report:</strong> our install command (the script this
            website serves) sends nothing itself when it ends with a text-to-cad that works: that
            text-to-cad counts the run, as telemetry (above). When it fails where no working text-to-cad can
            count the failure -- uv could not be installed, the script could not be downloaded or run,
            text-to-cad could not be installed, nothing could run the step that installs the plugin, or the
            script itself crashed -- it sends one report to api.texttocad.dev, once: a random ID made for
            that one run and kept nowhere on your computer, so nothing links the report to an install ID
            or to another run; the time by your computer’s clock; the stage that failed; an exit status;
            your operating system and processor type; uv’s version; whether a person or text-to-cad ran the
            command; and, for a crash, the error’s type and the function names and line numbers in our
            install script where it happened -- never the error’s message, a path or a file name. Our
            server adds the country the request comes from, which it works out from your IP address; it
            keeps neither the address nor anything finer than the country (to refuse a flood of reports,
            it counts those from one address for ten minutes, under a scrambled form of the address held
            only in memory). Like any request, it reaches our host with your IP address, the time and the
            user agent of the program that sent it (curl, wget, PowerShell or Python). When you run the
            install command, it says in a line near its start that it may send this report, wherever it
            could. When text-to-cad itself runs it (releases 0.11.12 and 0.11.13 do, and an earlier
            release as it moves your computer to the current one), nobody reads what it prints, so it
            says no such line: it then sends a report only if text-to-cad had already told you on that
            computer what it sends, or you had said yes, and never for a failure before the script’s
            Python part runs. Section 5 says when none is sent.
          </li>
          <li>
            <strong>The version check and automatic updates:</strong> at most once an hour, text-to-cad’s
            software on your computer asks the Python Package Index (PyPI) which text-to-cad release is the
            newest, and asks api.texttocad.dev for any notice we have posted for older releases (releases
            0.11.18 and earlier ask api.texttocad.dev for the newest release instead). Neither request carries
            an ID or anything about you or your work; like any request, each reaches its host, PyPI’s or ours,
            with your IP address, the time and a user agent that names text-to-cad’s software. They are not
            made in CI. Automatic updates are on unless you turned them off. While they are on, uv installed
            text-to-cad (as our install command does) and PyPI names a newer release, text-to-cad has uv
            download the newest release from PyPI, a new major version too, and installs it once no{" "}
            <code>cad</code> command is running and no viewer page is in view. Our install command, when you run it yourself, also
            brings a text-to-cad that is already installed to the newest release, from PyPI. Where the plugin’s
            automatic updates are on (our install command turns them on) and text-to-cad is newer than the
            release the plugin in your agent apps was last brought up to date for, however it got newer,
            text-to-cad then updates the plugin in your agent apps itself (<code>cad plugin install</code>): it
            downloads
            the plugin from GitHub and runs each agent app’s own install command. Releases 0.11.12 and
            0.11.13 instead download our install script from this website and run it. When an earlier
            release that updated itself brings your
            computer to the current one, text-to-cad installs itself from PyPI the same way, and runs our
            install script once if our install command set up your computer before. Section 5 says how to turn
            the check and the updates off.
          </li>
          <li>
            <strong>cad.fun, when you use it:</strong> nothing reaches cad.fun unless you sign in to it. Signed in,
            it keeps your account (the email address and name your sign-in gave it), the files you publish there
            with <code>cad push</code> or <code>cad run --share</code> (for a model, the source code that made it
            unless you say <code>--no-source</code>), the shares you make of them, which anyone with the link can
            open, what its machine builds and reads for you, and how much of that machine and of its storage you
            use. Section 6 says what it keeps, who can see it, how long it is kept and how to delete it.
          </li>
          <li>
            <strong>This website:</strong> page views, with the referring page, browser, device type
            and country, and which product on the Shop page you click through to a store, through
            Vercel Web Analytics, which sets no cookies. Each request also
            includes standard metadata: your IP address, the time and the user agent.
          </li>
        </ul>
        <p>
          We do not collect payment card data, health information, government identifiers, passwords
          (cad.fun has none: you sign in through GitHub, Google or a code mailed to you), API keys or other
          credentials of yours, or any sensitive category of personal data.
        </p>
      </LegalSection>

      <LegalSection title="2. How we use it">
        <ul>
          <li>
            Request metadata: only to deliver, secure and troubleshoot api.texttocad.dev and this
            website.
          </li>
          <li>Page-view and Shop-click statistics: only to understand, in aggregate, how this website is used.</li>
          <li>Version checks: only to answer them; we keep nothing from them beyond our host’s request logs.</li>
          <li>
            Telemetry: only to understand, in aggregate, how many people use text-to-cad and how
            often, how many files they work on and in which formats, what they build and how long it
            takes, where in the world it is used, which features, commands and options are used, which of the CAD views’ tools
            and settings are used and for how long (so we know which to improve and which matter
            less), which agent apps and
            operating systems to support, how often tools, builds and snapshots fail, and how often
            installing the plugin fails and in which agent app; and, from
            crash reports, to find and fix the bugs behind them.
          </li>
          <li>
            The install command’s failure reports: only to see, in aggregate, where installs fail before
            text-to-cad works, and to fix that.
          </li>
          <li>
            Your cad.fun account, files and usage: only to run cad.fun for you -- to sign you in, keep, show
            and share your files as you ask, run your builds and reads, mail you a sign-in code you ask for,
            and hold your account to its plan’s limits.
          </li>
        </ul>
        <p>
          We do not sell personal data, use it for advertising, or build profiles of you, and we do
          not track you across other sites or services.
        </p>
      </LegalSection>

      <LegalSection title="3. Who receives it">
        <ul>
          <li>
            <strong>Vercel Inc.</strong>, which hosts this website and api.texttocad.dev
            and processes their requests for us, and <strong>PostHog, Inc.</strong>, which stores and
            analyzes telemetry and the install command’s failure reports for us. PostHog never sees your
            IP address: only our server sends them to it, with the country it worked out and PostHog’s
            own location lookup turned off.
          </li>
          <li>
            <strong>Services the software contacts directly</strong>, under their own privacy
            policies. Our install command and updates download text-to-cad from the Python Package Index
            (PyPI), uv from its makers, Astral, when it is missing or too old, and the plugin from GitHub,
            itself or through your agent apps’ own install commands, which it runs;{" "}
            <code>cad update</code> asks PyPI which release is newest; some agent apps, such as Codex, also
            download text-to-cad from PyPI themselves the first time they start it after an install or an
            update, and install it if your computer has none; and the first time a model, or a tool it uses,
            needs them, text-to-cad has uv download the CAD kernel and the other packages they need from PyPI
            (and, where your computer’s Python is too new for them, a Python that uv provides). Skills reach the
            services you ask your agent to use, such as a fabrication service’s public specifications
            or your own printer on your local network. These requests send no personal data of ours;
            each service sees the request’s IP address, time and user agent.
          </li>
          <li>
            <strong>Cloudflare, Inc.</strong>, which runs cad.fun for us: its Workers serve it, D1 keeps
            the accounts and their records, Workers KV keeps short-lived sign-in records and the access of the
            computers and apps you allow, R2 keeps your files, Containers run your account’s machine, and
            its email sending delivers sign-in codes. It also keeps the links of the earlier share service,
            sealed so that it cannot open them without the link (section 6).
          </li>
          <li>
            <strong>GitHub or Google</strong>, if you sign in to cad.fun with one of them, under their own
            privacy policies: you sign in on their site, and they tell cad.fun who you are (section 6).
          </li>
          <li>
            <strong>Anyone you give a link to:</strong> a share’s link, or an export’s link while it lasts,
            opens the file to whoever has it (section 6).
          </li>
        </ul>
        <p>We share personal data with no one else, except where the law requires it.</p>
      </LegalSection>

      <LegalSection title="4. How long we keep it">
        <ul>
          <li>
            Vercel, our host, records each request to api.texttocad.dev and this website
            in its request logs, with the IP address, time and user agent it arrived with. We use those
            logs only to run and secure the services, and they are deleted within 30 days.
          </li>
          <li>
            Website analytics are kept as aggregate page-view statistics. The visitor identifier
            Vercel derives from a request is discarded after 24 hours.
          </li>
          <li>
            Telemetry is kept by PostHog for as long as our plan with it keeps events, currently one
            year, then deleted. We do not store IP addresses with it. Your install ID travels in the
            body of each request, which our host’s request logs do not record, and we never combine
            telemetry with those logs. The exceptions are a batch our server refuses, as malformed or
            as newer than it reads, and a crash report it leaves out as never text-to-cad’s bug: its logs then
            keep the name of the rule the batch broke, or of what it left out and how many, with the
            text-to-cad version that sent it, never your install ID or any other value from it. Turning telemetry off deletes everything stored under your
            install ID; PostHog carries the deletion out in the background, which can take some days.
            If our server cannot be reached at that moment, text-to-cad asks again until it can.
          </li>
          <li>
            The install command’s failure reports are kept by PostHog in the same way and for as long. We
            do not store IP addresses with them. A report carries no install ID and nothing that lasts
            beyond its one run, so turning telemetry off cannot find one that was already sent; a
            malformed report is logged as a malformed batch is, by the name of the rule it broke alone.
          </li>
          <li>
            What cad.fun keeps -- your account, your files, your shares, your builds’ records and your usage -- is
            kept until you delete it or your account; earlier revisions of a file, sign-in codes, export links and
            the earlier share service’s links go sooner (section 6).
          </li>
          <li>Everything text-to-cad stores locally stays on your computer until you delete it.</li>
        </ul>
      </LegalSection>

      <LegalSection title="5. Your choices and controls">
        <ul>
          <li>
            The plugin works without contacting us, apart from the hourly version check and, where
            automatic updates are on, the downloads that install an update (section 1).
          </li>
          <li>
            <strong>Telemetry is on once text-to-cad has told you.</strong> The first <code>cad</code>{" "}
            command you or your agent run says, once, in its output, that text-to-cad sends usage stats and
            crash reports and how to turn them off, and nothing is sent before that but the install
            command&rsquo;s failure report, which that command announces itself (below).{" "}
            <code>cad plugin install</code>, which our install command runs, says it before it starts on
            your apps. A command&rsquo;s help,{" "}
            <code>cad doctor</code>, <code>cad run</code> (whose output is its script&rsquo;s) and a command
            whose answer is JSON for a program to read say nothing of it: the next one does. If we ever send more than this
            policy describes, text-to-cad says so again before it does. Nothing is sent by default in CI or
            from a development install. Your choice is kept on your computer, as the{" "}
            <code>telemetry</code> setting in text-to-cad’s settings file, through restarts and updates, and
            one choice counts for every part of text-to-cad; a no stays a no. Turning telemetry off turns it
            off in every version of text-to-cad on your computer, and asks our server to delete everything
            stored under their install IDs. Nothing waits to
            send: what a command counts, and what any part of text-to-cad counted since its last send when it
            exits, wait in small files beside that setting until the next part of text-to-cad that sends, or a
            short-lived sender, takes them (a command or the viewer starts one once what commands counted has
            waited five minutes); turning telemetry off deletes those files too. What a model script&rsquo;s
            run counts waits first in a small file (256 at most) in text-to-cad&rsquo;s folder among your
            computer&rsquo;s temporary files, until the viewer or the next <code>cad</code> command moves it
            beside that setting, or deletes it unsent where telemetry is off.
          </li>
          <li>
            To turn telemetry off, run <code>cad telemetry off</code>, turn off{" "}
            <strong>Telemetry</strong> in Settings (under Privacy) in the CAD app or the viewer, which the cog
            at the foot of the side panel opens, or the logo at the top left where there is no side panel, or
            ask your agent to turn off CAD telemetry.
            Turning it off deletes the install ID on your computer and asks our server to delete
            everything stored under it. Turning it on again starts a new install ID, so nothing links
            the two. <code>cad telemetry on</code> turns it on, and{" "}
            <code>cad telemetry status</code> shows the setting and your install ID.
          </li>
          <li>
            Setting <code>DO_NOT_TRACK=1</code> or <code>CAD_TELEMETRY=0</code> (<code>CADGEN_TELEMETRY=0</code>{" "}
            before 0.10) where text-to-cad runs (your agent app’s environment, or the shell that runs a{" "}
            <code>cad</code> command or a model script) turns telemetry off for that process and the builds it
            asks for, whatever your setting says; <code>CAD_TELEMETRY=1</code> turns it on for that process the
            same way.
            Neither changes your setting, and the parts of text-to-cad that process starts to run on their
            own, a viewer started in the background and the short-lived sender, go by your setting.
          </li>
          <li>
            The install command’s failure report is not sent where <code>DO_NOT_TRACK=1</code> or{" "}
            <code>CAD_TELEMETRY=0</code> is set where you run the command (for example{" "}
            <code>curl -fsSL https://texttocad.dev/install.sh | DO_NOT_TRACK=1 sh</code>), where you turned
            telemetry off on that computer before (<code>cad telemetry off</code>, which the install command
            reads from text-to-cad’s settings file), or in CI. Set that way, the same variables also keep
            the plugin’s install it runs from being counted. Where text-to-cad itself runs the install
            command, no report is sent unless text-to-cad had told you first (section 1).
          </li>
          <li>
            To turn automatic updates off, run <code>cad update auto off</code>, or turn off{" "}
            <strong>Automatic updates</strong> in the viewer&rsquo;s Settings (under Updates);{" "}
            <code>cad update auto on</code> turns them on again. <code>cad plugin update auto off</code> stops
            text-to-cad from updating the plugin in your agent apps on its own (in releases 0.11.12 and
            0.11.13, from running our install script on its own). Setting <code>CAD_UPDATE_CHECK=0</code> where
            text-to-cad runs turns the hourly version check, and with it automatic updates, off for that
            process.
          </li>
          <li>
            Nothing reaches cad.fun unless you sign in to it (<code>cad login</code>, or its own sign-in page),
            and no file goes there unless you publish it (<code>cad push</code>, <code>cad run --share</code>).
            The first share on a computer is refused until you agree, and turning off{" "}
            <strong>Share by link</strong> in the viewer&rsquo;s Settings (under Privacy) refuses every share from
            that computer until you turn it on again; <code>cad status</code> says which.{" "}
            <code>cad logout</code> signs that computer out of cad.fun. You can delete a file, a share or your
            whole account, and revoke a personal token (section 6).
          </li>
          <li>
            You can uninstall the plugin at any time. Deleting text-to-cad’s cache and state folders, and
            its folder among your computer’s temporary files, removes everything it stored on your computer,
            including its recent-files list, but for a cad.fun sign-in kept in your system’s keychain, which{" "}
            <code>cad logout</code> removes; what its pages keep in your browser (section 1) goes when you
            clear that browser’s data for them. Uninstalling deletes nothing on cad.fun.
          </li>
          <li>You can block this website’s analytics with your browser’s settings or a content blocker.</li>
          <li>
            You can ask us what personal data we hold about you, or ask us to delete it, using the
            contact below.
          </li>
        </ul>
      </LegalSection>

      <LegalSection title="6. cad.fun: your account, your files and what you share">
        <ul>
          <li>
            <strong>Nothing reaches cad.fun on its own.</strong> On your computer, only{" "}
            <code>cad login</code>, <code>cad logout</code>, <code>cad status</code> (which, signed in, reads your
            account and its usage), <code>cad push</code>, <code>cad run --share</code> and{" "}
            <code>cad clone</code> reach cad.fun, each when you or your agent run it; nothing else in text-to-cad
            does. Without a sign-in (<code>cad login</code>, or a personal token in <code>CAD_TOKEN</code>),{" "}
            <code>cad push</code> fails before anything is uploaded. A build, an edit or a later run changes nothing on cad.fun until you push
            or share again.
          </li>
          <li>
            <strong>Signing in, and your account.</strong> You sign in on cad.fun with GitHub, with Google, or
            with a 6-digit code mailed to your address. Anyone may make an account: the first sign-in makes one.
            From GitHub, cad.fun asks to read your profile and your email addresses, and keeps your numeric GitHub
            ID, your primary email address, which GitHub must have verified, and your name (your username where
            you set none); from Google, your Google account’s ID, its email address, which Google must have
            verified, and your name; from a code, the address it was mailed to. It keeps no password, and no
            token of GitHub’s or Google’s. Your account holds the email address and name of its first sign-in,
            its plan and when it was made; and each way you sign in to it, with the address that way last gave
            and when it was first and last used. A later sign-in whose verified address is your account’s joins
            it.
          </li>
          <li>
            <strong>Sign-in codes.</strong> A code is mailed only to the address you type, from
            login@cad.fun, through Cloudflare’s email sending. It works for 10 minutes and 5 tries; cad.fun keeps
            only a digest of it, deleted once it is used, tried 5 times or expired. To refuse a flood, at most 5
            codes an hour are mailed to one address and 20 from one IP address, counted under a digest of each
            for that hour, and sign-ins by code and by <code>cad login</code> are held to 10 a minute from one IP
            address.
          </li>
          <li>
            <strong>Cookies and sessions.</strong> Signing in sets one cookie, <code>cad_session</code>{" "}
            (HttpOnly, Secure, SameSite=Lax), which keeps your browser signed in for 30 days from its last use.
            cad.fun keeps only a digest of it, with your account and when it was made, last used and expires, and
            deletes it when you sign out (the account page’s Sign out); once expired it signs no one in. While you
            sign in through GitHub or Google, a second cookie, <code>cad_signin</code>, binds that round trip to
            your browser for at most 10 minutes, and the page where you allow an app (below) sets one of its own
            for at most 10 minutes. cad.fun sets no other cookie, and its pages carry no analytics or advertising:
            its sign-in, account and consent pages are plain HTML with no script, and a document’s or a
            share’s page runs the viewer, which reaches nothing but cad.fun.
          </li>
          <li>
            <strong>Computers, tokens and apps.</strong> Every session and token cad.fun hands out, and every code
            it mails, is random, and it keeps only a digest of it (its SHA-256).
            <ul>
              <li>
                <code>cad login</code> shows a code, which you allow on cad.fun, signed in. The computer then
                keeps its access in your system’s keychain, or, where it has none, in a file only you can read in
                text-to-cad’s state folder. That access works for an hour and is renewed with a token that changes
                at each use; a copy of that token used after it was replaced ends the access. A computer’s access
                ends 30 days after its last renewal, at <code>cad logout</code>, which asks cad.fun to revoke it,
                or when you delete your account.
              </li>
              <li>
                <strong>Personal tokens</strong>, for CI (<code>CAD_TOKEN</code>), are made and revoked on your
                account page, each with a name, what it may do and when it expires (never, or after 30, 90 or 365
                days); cad.fun shows a token once, and keeps its digest, its name, its scopes and when it was
                made, expires and was last used.
              </li>
              <li>
                <strong>Apps.</strong> An app -- such as an agent app that connects to cad.fun’s MCP server,
                mcp.cad.fun -- asks for access through cad.fun’s own page (OAuth). Signed in, you see the app’s
                name, whether a website vouches for it, where its access is sent, and what it asks to do, each a
                box you may untick. <code>cad:read</code> lets it list, open and download your files, see your
                shares and builds, and have your machine (below) inspect, snapshot, check and export your files
                and anyone’s shares. <code>cad:build</code> lets it also upload, change and delete files, run your
                models on your machine and cancel those runs, and make and delete shares. What it is given works
                for one of cad.fun’s API and its MCP server, never both, for an hour at a time, renewed as a
                computer’s is; it ends 30 days after its last renewal, when the app signs out, or when you delete
                your account.
              </li>
            </ul>
            A computer, a personal token and an app given access to the API can also read your account’s email
            address, name, plan and usage. None of them can make a token or delete your account: only your
            browser, signed in to cad.fun, can.
          </li>
          <li>
            <strong>Your files.</strong> <code>cad push</code> keeps a file in your account under its name, its
            path in your project (such as <code>arm/XBF/arm.xbf</code>): each push of it is its next revision,
            and only what changed travels. cad.fun keeps the files’ bytes, compressed and named by their SHA-256,
            in R2 under your account, and in D1 each file’s name, kind and size, when it was made and changed,
            and which build made it, if one did. Only you can open them: on the file’s own page on cad.fun,
            signed in, or with a computer, token or app you allowed. They are not sealed as the earlier share
            service’s links are: the service reads them to show, share, build and export them. A file’s current
            revision, and any revision a share pins, is kept until you delete the file or your account; an earlier
            revision is deleted by a daily sweep once it is a day old. An account keeps 1 GiB at most. On your
            computer, text-to-cad’s recent-files list keeps each pushed file’s name, ID and revision on cad.fun
            and its share’s link, and its cache where each file’s bytes went, so the next push sends only what
            changed.
          </li>
          <li>
            <strong>What is uploaded.</strong> The file’s files, which its page on cad.fun draws:
            <ul>
              <li>
                for a model, its <code>.xbf</code> file and, unless you run <code>cad push</code> or{" "}
                <code>cad run --share</code> with <code>--no-source</code>, its source: the files its build used, as
                the <code>.xbf</code> records them (its script, the modules of its project it imported, the files it
                read and its project&rsquo;s dependency files such as <code>pyproject.toml</code>), inside its
                project, each only where its bytes are still the ones its build recorded, less what the
                project&rsquo;s own ignore rules skip (its <code>.gitignore</code> files, git&rsquo;s excludes, an{" "}
                <code>export-ignore</code> attribute, another repository inside it) and any hidden file. The{" "}
                <code>.xbf</code> names those files by their paths from its folder, with the names of its parts and
                its parameters’ names and values, a digest of each file, and the versions of the tools that built
                it;
              </li>
              <li>for a STEP, STL, 3MF, GLB or DXF file, the file itself.</li>
            </ul>
            A robot description, a KiCad board and a KiCad schematic are not pushed: they stay on your computer.
            Nothing outside the project goes, and no installed library: a file outside the project is left out,
            and said. The project is the folder you opened as one in the viewer, or the checkout the file is in,
            else the folder that holds the files, and never your home folder itself. Beside a model&rsquo;s
            source, a file of any other kind, such as a script, a README or a settings file, does not go, nor a
            hidden file or folder, nor a version control&rsquo;s folder (such as <code>.git</code>); every push
            lists each file of a model&rsquo;s source before anything is uploaded. Which files go is decided by
            their names and kinds, and of a model&rsquo;s source by whether each file&rsquo;s bytes are still the
            ones its build recorded; never by what a file says. A link (a symbolic link, a shortcut folder) goes
            only where the file it points to is itself one that would go, inside the project; any other link is
            left out, and said. The upload is made by the <code>cad</code> program on your computer.
          </li>
          <li>
            <strong>Shares.</strong> <code>--share</code> gives a file a link,{" "}
            <code>cad.fun/s/&lt;id&gt;</code>, with which anyone can open it in a browser, with no sign-in,
            download its files as a zip (for a model, with its source, unless you shared it with{" "}
            <code>--no-source</code>), and have their own cad.fun machine read it. A share holds the file’s name
            and its files; cad.fun adds nothing of your account to it, not your email address nor your name. It
            pins the revision you shared: a later push
            changes nothing anyone with the link sees until you share again. It lasts until you delete the share,
            the file or your account. The first share on a computer is refused until you agree: text-to-cad says
            what goes, where, who can open it, for how long and how to delete it, and text-to-cad’s skills tell
            your agent to ask you before it runs the command again. To refuse a flood, reads of shares are held to
            120 a minute from one IP address.
          </li>
          <li>
            <strong>Builds and reads on your machine.</strong> When you, a token or an app you allowed asks
            cad.fun to build a model, or to inspect, snapshot, check or export a file, the job runs on your
            account’s own machine: a container that holds no credential, reaches no network and sends no
            telemetry, and runs one job at a time from your account’s own queue. A job is given only what it
            needs -- a build its module, the files of yours it names and what the module last built; a read the
            file it reads -- in a working folder emptied first, and what the machine works out stays on its disk
            only while it is awake: it sleeps 90 seconds after its last job. Each design file a build writes or
            changes becomes the next revision of your file of its name. cad.fun keeps a record of each build -- its module, its state,
            when it ran and for how long, and its result, with the last 20,000 characters of its output and its
            errors -- until you delete your account. An export answers a link with which anyone who has it can
            download the exported file for an hour; cad.fun deletes the export’s record after a day.
          </li>
          <li>
            <strong>Your usage.</strong> cad.fun measures, for your account’s plan, how long your machine is
            awake each calendar month (UTC), kept as one number a month until you delete your account, and how
            many bytes your files hold. The account page and <code>cad status</code> show both against the free
            plan’s limits: 5 hours a month and 1 GiB.
          </li>
          <li>
            <strong>Deleting.</strong> Deleting a file (<code>DELETE /v1/files/&lt;name&gt;</code>, with a token
            or an app that may change files) deletes every revision and share of it at once, and its bytes, where
            no other file of yours holds the same, within two days, at the daily sweep. Deleting a share (
            <code>DELETE /v1/shares/&lt;id&gt;</code>, the same way) ends its link at once. Deleting your account
            (<code>DELETE /v1/account</code>, from your browser signed in, confirmed with your account’s email
            address) first ends the access of every computer and app you allowed, then deletes at once your
            account, every way you sign in, your sessions, personal tokens, files, revisions, shares, builds’
            records, usage and exports’ records; the daily sweep deletes your files’ bytes within a day. The
            account page does not yet list your files and shares or delete an account: ask us (section 9), and
            we will.
          </li>
          <li>
            <strong>No logs.</strong> cad.fun keeps no log of requests: the service writes nothing of a request
            anywhere, and Cloudflare’s own record of each request is turned off. Cloudflare carries the traffic
            under its own privacy policy, and while a request is being served, whoever runs the service could see
            it in Cloudflare’s live view of requests. The limits a minute above are counted by Cloudflare’s rate
            limiting, which keeps nothing in cad.fun’s storage.
          </li>
          <li>
            <strong>The earlier share service’s links.</strong> Links an earlier release of text-to-cad made with{" "}
            <code>cad share</code> (<code>cad.fun/&lt;id&gt;</code>) still open, and <code>cad clone</code> still
            copies them, until they expire, 7 days after they were last shared: one asked for after that is
            deleted, and a storage rule deletes every object of that service 8 days after it was stored. Each is
            sealed at rest with AES-256-GCM under a key that the service derives from the link’s ID and keeps no
            copy of, so someone who reads the storage alone can neither open one nor tell which link it belongs
            to; the service unseals one only while it serves a request for it. A share’s delete link still
            deletes it at once. Nothing new can be shared there.
          </li>
          <li>
            <strong>Cloning.</strong> <code>cad clone</code> downloads a link’s files from cad.fun -- a share’s,
            an earlier share’s while it lives, or, signed in, your own file’s -- and writes them into a new folder
            on your computer: for a model, its <code>.xbf</code> file and the source the link holds. It runs and
            builds nothing, and it writes nothing if the link holds a source file the model&rsquo;s build record
            does not name byte for byte, or any file a share of its kind never holds, such as a hidden file, an
            agent&rsquo;s settings or instructions, or a file Python runs on its own. It adds the file it wrote,
            with the link, to text-to-cad&rsquo;s recent-files list on your computer, and, signed in, asks cad.fun
            whether your account owns it, so that a later push of it goes to the same file.
          </li>
        </ul>
      </LegalSection>

      <LegalSection title="7. Children">
        <p>
          text-to-cad is not directed to children under 13, and we do not knowingly collect their
          personal data.
        </p>
      </LegalSection>

      <LegalSection title="8. Changes">
        <p>We will post any change to this policy on this page and update the date above.</p>
      </LegalSection>

      <LegalSection title="9. Contact">
        <p>
          Thompson Labs LLC. For privacy questions and requests, open an issue at <IssuesLink />.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
