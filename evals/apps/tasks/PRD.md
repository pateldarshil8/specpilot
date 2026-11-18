# TaskBoard Product Requirements

## Purpose

TaskBoard is a tiny fictional to-do list used to test an agentic QA tool. It runs entirely in the browser on a single page (`/`). All data is synthetic.

## Adding tasks

- A task is added by typing a title in the **Task title** field and pressing **Add task**. The new task appears in the list and the field is cleared.
- A title that is empty or contains only spaces is rejected with the message "Task title is required". No task is added.

## Title length

- A title of exactly 60 characters is accepted.
- A title longer than 60 characters (for example 61) is rejected with the message "Title must be 60 characters or fewer". No task is added.

## Completing tasks

- Ticking the checkbox of a task marks it as done and shows a "Done" label on that task.
- The counter above the list shows how many tasks are still open, in the form "2 open". Example: with three tasks of which one is done, it reads "2 open".

## Filters

- The **Active** filter lists only the tasks that are not done.
- The **Done** filter lists only the tasks that are done.

## Deleting tasks

- Each task has a **Delete** button. Deleting a task removes it from the list and the counter updates.

## Clearing completed tasks

- The **Clear completed** button removes every done task and keeps the tasks that are still open.

## Persistence

- Tasks are kept when the page is reloaded.

## Privacy

- Tasks are stored only in the browser and are never sent to a server.
