import type { Metadata } from "next";
import { IssuesLink, LegalPage, LegalSection } from "@/components/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description:
    "How Thompson Labs Inc. handles personal data for text-to-cad: what is collected, including text-to-cad's telemetry (usage counts and crash reports), its install command's failure report, its hourly version check and its automatic updates, and the feedback you send, why, who receives it, how long it is kept, and your controls.",
  alternates: { canonical: "/privacy-policy" },
};

export default function PrivacyPolicyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="December 21, 2026">
      <LegalSection>
        <p>
          This policy describes how Thompson Labs Inc. (“we”, “us”) handles personal data for
          text-to-cad: the text-to-cad plugin and its skills, the text-to-cad software they run (the packages{" "}
          <code>cad</code>, <code>cad-server</code> and <code>cad-mcp</code>, named cadgen
          before 0.10), and this website, texttocad.dev. text-to-cad runs on
          your computer. Your prompts, models, drawings and files stay there, and we do not collect
          them.
        </p>
      </LegalSection>

      <LegalSection title="1. Personal data we collect">
        <ul>
          <li>
            <strong>The plugin and its software:</strong> your prompts, models, drawings, file names and
            paths never leave your computer. There are no accounts. Your agent and the local runtime
            process your work on your computer and do not send it to us.
          </li>
          <li>
            <strong>Telemetry: usage counts and crash reports, when it is on.</strong> text-to-cad’s
            long-running parts -- the CAD app that shows models in your agent app (the plugin’s{" "}
            <code>cad-mcp</code> server) and the viewer in your browser (<code>cad viewer</code>), and
            in earlier releases the build daemon that built models for them -- send to api.texttocad.dev,
            with what <code>cad</code> commands and model scripts counted, at most once every five
            minutes while you use them and once as each stops:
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
            your files, models, file or folder names, prompts, tool arguments or anything you type. A{" "}
            <code>cad</code> command or model script sends nothing itself: it keeps what it counted (a
            build, an export, a snapshot, a drawing, a crash) on your computer for the next part of text-to-cad
            that sends; when nothing has sent it for five minutes, the next <code>cad</code> command
            starts a short-lived sender in the background, which sends it and exits; how such an update from
            an earlier release went, and how a run that installed or updated the plugin in your agent apps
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
            it counts those from one address for a minute, under a scrambled form of the address, never
            the address itself). Like any request, it reaches our host with your IP address, the time and the
            user agent of the program that sent it (curl, wget, PowerShell or Python). When you run the
            install command, it says in a line near its start that it may send this report, wherever it
            could. It sends this report only if you turned telemetry on (section 5). When text-to-cad
            itself runs it (releases 0.11.12 and 0.11.13 do, and an earlier
            release as it moves your computer to the current one), nobody reads what it prints, so it
            says no such line: it then sends a report only if you had said yes to telemetry on that
            computer, and never for a failure before the script’s Python part runs. Section 5 says when
            none is sent.
          </li>
          <li>
            <strong>Feedback, when you send it:</strong> the feedback form in the CAD app and the viewer
            sends nothing until you press Send. Then it sends to api.texttocad.dev: whether it is a bug, an
            idea or something else; what you wrote (which a bug reported from an error may leave out); your
            email address, only if you give one so we can reply; up to three screenshots, only if you take
            or add them, shown with a file’s name instead of its path and drawn again in your browser, which
            drops a photo’s metadata, such as where it was taken; and, unless you turn off Include
            diagnostics, the text-to-cad version, your operating system, which agent app ran it, its
            language and, for a bug, the error you were shown, with every file and folder path taken out.
            Our server adds the country the request comes from, which it works out from your IP address; it
            keeps neither the address nor the user agent. Feedback is kept privately and never
            combined with telemetry.
          </li>
          <li>
            <strong>The version check and automatic updates:</strong> at most once an hour, text-to-cad’s
            software on your computer asks the Python Package Index (PyPI) which text-to-cad release is the
            newest, and asks api.texttocad.dev for any notice we have posted for older releases (releases
            0.11.18 and earlier ask api.texttocad.dev for the newest release instead). Neither request carries
            an ID or anything about you or your work; like any request, each reaches its host, PyPI’s or ours,
            with your IP address, the time and a user agent that names text-to-cad’s software. They are not
            made in CI. Automatic updates are on unless you turned them off. While they are on, and PyPI
            names a newer release, text-to-cad downloads the newest release from PyPI and installs it as its
            server next starts, a new major version too. Our install command, when you run it yourself, also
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
            <strong>This website:</strong> page views, with the referring page, browser, device type
            and country, counted by Cloudflare Web Analytics, which sets no cookies. Each request also
            includes standard metadata: your IP address, the time and the user agent.
          </li>
        </ul>
        <p>
          We do not collect payment card data, health information, government identifiers, passwords,
          API keys or other credentials, or any sensitive category of personal data.
        </p>
      </LegalSection>

      <LegalSection title="2. How we use it">
        <ul>
          <li>
            Request metadata: only to deliver, secure and troubleshoot api.texttocad.dev and this
            website.
          </li>
          <li>Page-view statistics: only to understand, in aggregate, how this website is used.</li>
          <li>Version checks: only to answer them; we keep nothing from them.</li>
          <li>
            Telemetry: only to understand, in aggregate, how many people use text-to-cad and how
            often, how many files they work on and in which formats, what they build and how long it
            takes, where in the world it is used, which features are used, which of the CAD views’ tools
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
            Feedback: only to read it, to fix what it reports and weigh what it asks for, and, when you
            gave your email, to reply to you.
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
            <strong>Cloudflare, Inc.</strong>, which hosts this website and api.texttocad.dev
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
            update, and install it if your computer has none. Skills reach the
            services you ask your agent to use, such as a fabrication service’s public specifications
            or your own printer on your local network. These requests send no personal data of ours;
            each service sees the request’s IP address, time and user agent.
          </li>
        </ul>
        <p>We share personal data with no one else, except where the law requires it.</p>
      </LegalSection>

      <LegalSection title="4. How long we keep it">
        <ul>
          <li>
            Cloudflare, our host, receives each request to api.texttocad.dev and this website with the
            IP address, time and user agent it arrived with, and uses them only to deliver and protect the
            services. We keep no request logs: api.texttocad.dev’s log holds only the lines our server
            writes (below), never an IP address, and they are deleted within 7 days.
          </li>
          <li>
            Website analytics are kept by Cloudflare as aggregate page-view statistics, with no identifier
            of a visitor.
          </li>
          <li>
            Telemetry is kept by PostHog for as long as our plan with it keeps events, currently one
            year, then deleted. We do not store IP addresses with it. Your install ID travels in the
            body of each request, which no log records, and we never combine telemetry with request
            metadata. The exceptions are a batch our server refuses, as malformed or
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
            Feedback, and any screenshots with it, is kept until we have dealt with it, or until you ask us
            to delete it.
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
            <strong>Telemetry is off unless you turn it on.</strong> The viewer and the CAD app ask with a card,
            Allow or No thanks, until you answer; closing it is a no. One answer covers usage counts, crash
            reports and the install command&rsquo;s failure report. The install command and the first{" "}
            <code>cad</code> command you run say once, in one line, that telemetry is off and that{" "}
            <code>cad telemetry on</code> turns it on; neither asks or waits. Being asked or told turns nothing
            on, and nothing is sent until you say yes.{" "}
            <code>cad plugin install</code>, which our install command runs, says it before it starts on
            your apps. A command&rsquo;s help, and a
            command whose answer is JSON for a program to read, say nothing of it: the next one does. If we ever send more than you
            said yes to, text-to-cad asks again and sends nothing more until you say yes. Releases before
            opt-in sent telemetry once they had told you; if you never answered then, they and this release
            send nothing until you turn it on. Your choice is kept on your computer, as the{" "}
            <code>telemetry</code> setting in text-to-cad’s settings file, through restarts and updates, and
            one choice counts for every part of text-to-cad; a no stays a no. Turning telemetry off turns it
            off in every version of text-to-cad on your computer, and asks our server to delete everything
            stored under their install IDs. Nothing waits to
            send: what a command or a model script counts, and what any part of text-to-cad counted since its
            last send when it exits, wait in small files beside that setting until the next part of text-to-cad
            sends them, or a sender the next command starts once they have waited five minutes; turning
            telemetry off deletes those files too.
          </li>
          <li>
            To turn telemetry on, run <code>cad telemetry on</code> or use <strong>Telemetry</strong> in the
            menu of the CAD app or the viewer (the logo at the top left, over any open model). To turn it
            off, run <code>cad telemetry off</code>, use the same menu item, or ask your agent to turn off
            CAD telemetry.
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
            The install command’s failure report is sent only where you turned telemetry on (on that
            computer before, or with <code>CAD_TELEMETRY=1</code> where you run the command), and never where{" "}
            <code>DO_NOT_TRACK=1</code> or{" "}
            <code>CAD_TELEMETRY=0</code> is set where you run the command (for example{" "}
            <code>curl -fsSL https://texttocad.dev/install.sh | DO_NOT_TRACK=1 sh</code>), where you turned
            telemetry off on that computer before (<code>cad telemetry off</code>, which the install command
            reads from text-to-cad’s settings file), or in CI. Set that way, the same variables also keep
            the plugin’s install it runs from being counted. Where text-to-cad itself runs the install
            command, no report is sent unless you had said yes on that computer (section 1).
          </li>
          <li>
            To turn automatic updates off, run <code>cad update auto off</code>;{" "}
            <code>cad update auto on</code> turns them on again. <code>cad plugin update auto off</code> stops
            text-to-cad from updating the plugin in your agent apps on its own (in releases 0.11.12 and
            0.11.13, from running our install script on its own). Setting <code>CAD_UPDATE_CHECK=0</code> where
            text-to-cad runs turns the hourly version check, and with it automatic updates, off for that
            process.
          </li>
          <li>
            You can uninstall the plugin at any time. Deleting text-to-cad’s cache and state folders
            removes everything it stored on your computer, including its recent-files list.
          </li>
          <li>You can block this website’s analytics with your browser’s settings or a content blocker.</li>
          <li>
            Feedback is sent only when you press Send. To have feedback you sent deleted, send feedback
            quoting the reference it gave you; we delete it.
          </li>
          <li>
            You can ask us what personal data we hold about you, or ask us to delete it, using the
            contact below.
          </li>
        </ul>
      </LegalSection>

      <LegalSection title="6. Children">
        <p>
          text-to-cad is not directed to children under 13, and we do not knowingly collect their
          personal data.
        </p>
      </LegalSection>

      <LegalSection title="7. Changes">
        <p>We will post any change to this policy on this page and update the date above.</p>
      </LegalSection>

      <LegalSection title="8. Contact">
        <p>
          Thompson Labs Inc. For privacy questions and requests, open an issue at <IssuesLink />.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
