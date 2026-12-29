# Workline

The workline is the unit of work: one name, used for the branch in every repository it touches
and for the tag on its commits. Issues say why, commits say what, and the name ties them
together.

A workline is a collection of fixes, features and refactors, and one is enough.

Issues and commits are many to many. An issue may take commits in several repositories, and a
branch may serve several issues. A repository can join with no issue of its own. Issues are
filed where they help, never to make the structure complete.

The relation is kept in Git, in each commit's [tag](README.md#commit-grammar), so history
explains itself without GitHub.

Work uncovers work. A refactor that clears the way belongs to the workline: it takes its tag,
in its own commit, before the change it enables. An unrelated fix or improvement of one commit
rides along as `[fix]` or `[bonus]`. Anything larger is its own workline.

```mermaid
flowchart LR
    subgraph issues["Issues"]
        I0["app#10<br/>Login [login]"]
        I1["app#12<br/>Login form"]
        I2["app#14<br/>Session timeout"]
        I3["docs#13<br/>Document login"]
        I0 --> I1
        I0 --> I2
        I0 --> I3
    end

    subgraph commits["Commits"]
        subgraph docs_commits["repo: docs"]
            C5(["Document timeout<br/>[login]"])
            C6(["Document login<br/>[login #13]"])
        end
        subgraph app_commits["repo: app"]
            C1(["Refactor session store<br/>[login]"])
            C2(["Add login form<br/>[login #12]"])
            C3(["Fix session timeout<br/>[login #14]"])
            C4(["Fix config typo<br/>[fix]"])
        end
    end

    subgraph branches["Branches"]
        subgraph docs_branches["repo: docs"]
            B2["login"] --> M2(["main"])
        end
        subgraph app_branches["repo: app"]
            B1["login"] --> M1(["main"])
        end
    end

    I1 -.-> C2
    I2 -.-> C3
    I2 -.-> C5
    I3 -.-> C6

    I0 ~~~ C1
    I3 ~~~ C4
    C4 --> B1
    C6 --> B2
```

Every smaller case is this model with parts left out: one issue, one repository, one commit is
still a workline.
