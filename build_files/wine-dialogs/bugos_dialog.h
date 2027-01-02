/*
 * BugOS: Windows programs get the BugOS file window (build_files/wine-fixes.sh).
 *
 * Wine's own file dialogs and folder window are replaced by BugOS Files: this header asks the Linux helper
 * /usr/libexec/bugos-wine-chooser to show the BugOS file chooser and hands the answer back as Windows paths.
 * Whenever that does not work (no helper, no screen) the caller goes on with Wine's own dialog.
 *
 * Included by comdlg32 (filedlg.c, itemdlg.c), shell32 (brsfolder.c) and explorer.exe.
 */

#ifndef __BUGOS_DIALOG_H
#define __BUGOS_DIALOG_H

#define BUGOS_CHOOSER "/usr/libexec/bugos-wine-chooser"
#define BUGOS_FILES   "/usr/bin/bugos-files"

enum bugos_answer
{
    BUGOS_UNAVAILABLE = -1,     /* use Wine's own dialog */
    BUGOS_CANCELLED,
    BUGOS_CHOSEN
};

struct bugos_request
{
    const char *mode;           /* "open", "open-multiple", "save" or "folder" */
    const WCHAR *title;         /* may be NULL */
    const WCHAR *dir;           /* the folder to start in, may be NULL */
    BOOL dir_fixed;             /* TRUE: start in 'dir', FALSE: only when BugOS remembers no folder */
    const WCHAR *name;          /* suggested file name, may be NULL */
    const WCHAR *button;        /* text of the OK button, may be NULL */
    const WCHAR *ending;        /* default extension without the dot, may be NULL */
    BOOL extend;                /* saving: put the extension of the file type behind a name without one */
    UINT filter_count;
    UINT filter_index;          /* from 1 */
    const WCHAR **filters;      /* filter_count pairs: name, patterns ("*.txt;*.log") */
};

struct bugos_reply
{
    UINT filter_index;          /* from 1, 0 when there are no file types */
    UINT count;
    WCHAR **paths;              /* Windows paths */
};

typedef LONG (WINAPI *bugos_spawn_t)( char * const argv[], int wait );

struct bugos_run
{
    bugos_spawn_t spawn;
    char *argv[4];
    LONG status;        /* NTSTATUS: 0 when the helper ended well */
};

static void *bugos_alloc( SIZE_T size )
{
    return HeapAlloc( GetProcessHeap(), HEAP_ZERO_MEMORY, size );
}

static void bugos_free( void *ptr )
{
    HeapFree( GetProcessHeap(), 0, ptr );
}

static bugos_spawn_t bugos_spawn(void)
{
    return (bugos_spawn_t)GetProcAddress( GetModuleHandleW( L"ntdll.dll" ), "__wine_unix_spawnvp" );
}

/* The Linux path of a Windows path. The result is on the process heap. */
static char *bugos_unix_path( const WCHAR *path )
{
    char *(CDECL *get_unix)( const WCHAR * );
    WCHAR full[MAX_PATH * 4];
    DWORD len;

    get_unix = (void *)GetProcAddress( GetModuleHandleW( L"kernel32.dll" ), "wine_get_unix_file_name" );
    if (!get_unix || !path || !*path) return NULL;
    len = GetFullPathNameW( path, ARRAYSIZE(full), full, NULL );
    if (!len || len >= ARRAYSIZE(full)) return NULL;
    return get_unix( full );
}

/* The Windows path of a Linux path. The result is on the process heap. */
static WCHAR *bugos_dos_path( const char *path )
{
    WCHAR *(CDECL *get_dos)( const char * );

    get_dos = (void *)GetProcAddress( GetModuleHandleW( L"kernel32.dll" ), "wine_get_dos_file_name" );
    return get_dos ? get_dos( path ) : NULL;
}

/* One field of the request file: the text in UTF-8 and a NUL. */
static BOOL bugos_put_utf8( HANDLE file, const char *text )
{
    DWORD size = lstrlenA( text ) + 1, done;

    return WriteFile( file, text, size, &done, NULL ) && done == size;
}

static BOOL bugos_put( HANDLE file, const WCHAR *text )
{
    char *utf8;
    int size;
    BOOL ret;

    if (!text) return bugos_put_utf8( file, "" );
    size = WideCharToMultiByte( CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL );
    if (!size || !(utf8 = bugos_alloc( size ))) return FALSE;
    WideCharToMultiByte( CP_UTF8, 0, text, -1, utf8, size, NULL, NULL );
    ret = bugos_put_utf8( file, utf8 );
    bugos_free( utf8 );
    return ret;
}

static BOOL bugos_write_request( const WCHAR *filename, const struct bugos_request *req )
{
    WCHAR module[MAX_PATH], *program = module, *p;
    char number[16], *dir;
    HANDLE file;
    UINT i;
    BOOL ret;

    file = CreateFileW( filename, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, NULL );
    if (file == INVALID_HANDLE_VALUE) return FALSE;

    module[0] = 0;
    GetModuleFileNameW( NULL, module, ARRAYSIZE(module) );
    for (p = module; *p; p++) if (*p == '\\' || *p == '/') program = p + 1;
    wsprintfA( number, "%u", req->filter_index );
    dir = bugos_unix_path( req->dir );

    ret = bugos_put_utf8( file, "bugos-dialog-1" ) && bugos_put_utf8( file, req->mode ) &&
          bugos_put( file, req->title ) && bugos_put_utf8( file, dir ? dir : "" ) &&
          bugos_put_utf8( file, req->dir_fixed ? "1" : "0" ) && bugos_put( file, req->name ) &&
          bugos_put( file, req->button ) && bugos_put( file, req->ending ) &&
          bugos_put_utf8( file, req->extend ? "1" : "0" ) && bugos_put( file, program ) &&
          bugos_put_utf8( file, number );
    for (i = 0; ret && i < req->filter_count * 2; i++) ret = bugos_put( file, req->filters[i] );

    bugos_free( dir );
    CloseHandle( file );
    return ret;
}

/* The answer file: "ok" or "cancel", the number of the file type, and the Linux paths, each with a NUL. */
static enum bugos_answer bugos_read_reply( const WCHAR *filename, struct bugos_reply *reply )
{
    enum bugos_answer ret = BUGOS_UNAVAILABLE;
    DWORD size, done, fields = 0;
    char *data = NULL, *p, *end;
    HANDLE file;

    file = CreateFileW( filename, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL );
    if (file == INVALID_HANDLE_VALUE) return ret;
    size = GetFileSize( file, NULL );
    if (size && size < 0x400000 && (data = bugos_alloc( size + 1 )) &&
        ReadFile( file, data, size, &done, NULL ) && done == size && !data[size - 1])
    {
        end = data + size;
        for (p = data; p < end; p += lstrlenA( p ) + 1) fields++;

        if (!lstrcmpA( data, "cancel" )) ret = BUGOS_CANCELLED;
        else if (!lstrcmpA( data, "ok" ) && fields >= 3 && (reply->paths = bugos_alloc( fields * sizeof(*reply->paths) )))
        {
            p = data + lstrlenA( data ) + 1;
            for (reply->filter_index = 0; *p >= '0' && *p <= '9'; p++)
                reply->filter_index = reply->filter_index * 10 + *p - '0';
            for (p += lstrlenA( p ) + 1; p < end; p += lstrlenA( p ) + 1)
                if ((reply->paths[reply->count] = bugos_dos_path( p ))) reply->count++;
            if (reply->count) ret = BUGOS_CHOSEN;
        }
    }
    bugos_free( data );
    CloseHandle( file );
    return ret;
}

static void bugos_free_reply( struct bugos_reply *reply )
{
    UINT i;

    for (i = 0; i < reply->count; i++) bugos_free( reply->paths[i] );
    bugos_free( reply->paths );
    memset( reply, 0, sizeof(*reply) );
}

static DWORD WINAPI bugos_run_helper( void *arg )
{
    struct bugos_run *run = arg;

    run->status = run->spawn( run->argv, TRUE );
    return 0;
}

/* Wait for the helper as a modal dialog does: the window behind it is disabled and messages keep being handled. */
static void bugos_wait( HANDLE thread, HWND owner )
{
    BOOL disabled = FALSE, quit = FALSE;
    int quit_code = 0;
    MSG msg;

    if (owner) owner = GetAncestor( owner, GA_ROOT );
    if (owner == GetDesktopWindow()) owner = NULL;
    if (owner && IsWindowEnabled( owner ))
    {
        EnableWindow( owner, FALSE );
        disabled = TRUE;
    }
    while (MsgWaitForMultipleObjects( 1, &thread, FALSE, INFINITE, QS_ALLINPUT ) == WAIT_OBJECT_0 + 1)
    {
        while (PeekMessageW( &msg, NULL, 0, 0, PM_REMOVE ))
        {
            if (msg.message == WM_QUIT)
            {
                quit = TRUE;
                quit_code = msg.wParam;
                continue;
            }
            TranslateMessage( &msg );
            DispatchMessageW( &msg );
        }
    }
    WaitForSingleObject( thread, INFINITE );
    if (disabled) EnableWindow( owner, TRUE );
    if (owner) SetForegroundWindow( owner );
    if (quit) PostQuitMessage( quit_code );
}

/* Show the BugOS file chooser and wait for the answer. */
static inline enum bugos_answer bugos_choose( HWND owner, const struct bugos_request *req, struct bugos_reply *reply )
{
    static char chooser[] = BUGOS_CHOOSER;
    WCHAR temp[MAX_PATH], request[MAX_PATH], answer[MAX_PATH];
    enum bugos_answer ret = BUGOS_UNAVAILABLE;
    struct bugos_run run;
    HANDLE thread;

    memset( reply, 0, sizeof(*reply) );
    memset( &run, 0, sizeof(run) );
    if (!(run.spawn = bugos_spawn())) return ret;
    if (!GetTempPathW( ARRAYSIZE(temp), temp )) return ret;
    if (!GetTempFileNameW( temp, L"bgq", 0, request )) return ret;
    if (!GetTempFileNameW( temp, L"bga", 0, answer ))
    {
        DeleteFileW( request );
        return ret;
    }

    run.argv[0] = chooser;
    run.argv[1] = NULL;
    run.argv[2] = NULL;
    if (bugos_write_request( request, req ) && (run.argv[1] = bugos_unix_path( request )) &&
        (run.argv[2] = bugos_unix_path( answer )))
    {
        if ((thread = CreateThread( NULL, 0, bugos_run_helper, &run, 0, NULL )))
        {
            bugos_wait( thread, owner );
            CloseHandle( thread );
            if (!run.status) ret = bugos_read_reply( answer, reply );
        }
    }

    bugos_free( run.argv[1] );
    bugos_free( run.argv[2] );
    DeleteFileW( request );
    DeleteFileW( answer );
    if (ret != BUGOS_CHOSEN) bugos_free_reply( reply );
    return ret;
}

/* Show a folder, or a file in its folder ('select'), in BugOS Files. FALSE: use Wine's own window. */
static inline BOOL bugos_show_folder( const WCHAR *path, BOOL select )
{
    static char files[] = BUGOS_FILES;
    static char kies[] = "--kies";
    bugos_spawn_t spawn = bugos_spawn();
    char *argv[4], *unix_path = NULL;
    BOOL ret;

    if (!spawn) return FALSE;
    if (path && *path && !(unix_path = bugos_unix_path( path ))) return FALSE;

    argv[0] = files;
    argv[1] = select && unix_path ? kies : unix_path;
    argv[2] = select && unix_path ? unix_path : NULL;
    argv[3] = NULL;
    ret = !spawn( argv, FALSE );
    bugos_free( unix_path );
    return ret;
}

#endif /* __BUGOS_DIALOG_H */
