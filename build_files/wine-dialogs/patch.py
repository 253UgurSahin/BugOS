#!/usr/bin/python3
"""Puts the BugOS file window into Wine's source (build_files/wine-fixes.sh).

    patch.py <wine source folder>

Four places in Wine open a window of their own to browse files: the classic Open and Save dialogs (comdlg32,
filedlg.c), the newer ones (comdlg32, itemdlg.c), the folder picker (shell32, brsfolder.c) and the file window that
opens for a folder (explorer.exe). Each of them first asks BugOS (bugos_dialog.h) and only shows Wine's own window
when that is not possible. All places are found by their text; when one is not there (another Wine version), nothing
is changed and the exit status is 1.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

INCLUDE = '#include "wine/bugos_dialog.h"\n'

CLASSIC = INCLUDE + r'''
/* BugOS: the BugOS file window instead of this dialog. FALSE: show Wine's dialog. */
static BOOL bugos_classic_dialog( FileOpenDlgInfos *info, BOOL *ret )
{
    OPENFILENAMEW *ofn = info->ofnInfos;
    OPENFILENAMEA *ofnA = (OPENFILENAMEA *)info->ofnInfos;
    BOOL save = !!(info->DlgInfos.dwDlgProp & FODPROP_SAVEDLG);
    BOOL multiple = !save && (ofn->Flags & OFN_ALLOWMULTISELECT);
    struct bugos_request req = { 0 };
    struct bugos_reply reply;
    enum bugos_answer answer;
    WCHAR *start = NULL, *list, *dest, *folder, *base, *ext;
    const WCHAR *p, *name = NULL;
    DWORD length, offset, ext_offset = 0, size, count, i;
    UINT filters = 0;

    /* a template adds controls of the program's own to the dialog, which only Wine's dialog can show */
    if (ofn->Flags & (OFN_ENABLETEMPLATE | OFN_ENABLETEMPLATEHANDLE)) return FALSE;
    if (!(ofn->Flags & OFN_EXPLORER) && (multiple || (ofn->Flags & OFN_ENABLEHOOK))) return FALSE;
    if (!ofn->lpstrFile || !ofn->nMaxFile) return FALSE;

    for (p = info->filter; p && *p; p += lstrlenW( p ) + 1, filters++)
        p += lstrlenW( p ) + 1;
    if (filters && !(req.filters = bugos_alloc( filters * 2 * sizeof(*req.filters) ))) return FALSE;
    for (p = info->filter, i = 0; i < filters * 2; i++, p += lstrlenW( p ) + 1) req.filters[i] = p;

    if (info->filename && info->filename[0])
    {
        /* a path in the suggested name says where to start */
        for (p = base = info->filename; *p; p++)
            if (*p == '\\' || *p == '/' || *p == ':') base = (WCHAR *)p + 1;
        if (base != info->filename && (start = bugos_alloc( (base - info->filename + 1) * sizeof(WCHAR) )))
            memcpy( start, info->filename, (base - info->filename) * sizeof(WCHAR) );
        if (*base && !wcspbrk( base, L"*?" )) name = base;
    }

    req.mode = save ? "save" : multiple ? "open-multiple" : "open";
    req.title = info->title;
    req.dir = start ? start : info->initdir;
    req.dir_fixed = req.dir && *req.dir;
    req.name = name;
    req.ending = info->defext;
    req.extend = info->defext != NULL;
    req.filter_count = filters;
    req.filter_index = !filters ? 0 : !ofn->nFilterIndex ? 1 : min( ofn->nFilterIndex, filters );

    answer = bugos_choose( ofn->hwndOwner, &req, &reply );
    bugos_free( req.filters );
    bugos_free( start );
    if (answer == BUGOS_UNAVAILABLE) return FALSE;

    *ret = FALSE;
    if (answer == BUGOS_CANCELLED) return TRUE;

    count = multiple ? reply.count : 1;
    for (length = 1, i = 0; i < count; i++) length += lstrlenW( reply.paths[i] ) + 1;
    folder = bugos_alloc( (lstrlenW( reply.paths[0] ) + 2) * sizeof(WCHAR) );
    list = bugos_alloc( (length + MAX_PATH) * sizeof(WCHAR) );
    if (!folder || !list) goto done;

    lstrcpyW( folder, reply.paths[0] );
    base = PathFindFileNameW( folder );
    if (base - folder > 3) base[-1] = 0;    /* "C:\dir", but "C:\" stays */
    else *base = 0;

    if (count == 1)
    {
        lstrcpyW( list, reply.paths[0] );
        length = lstrlenW( list ) + 1;
        base = PathFindFileNameW( list );
        offset = base - list;
        ext = PathFindExtensionW( base );
        if (*ext) ext_offset = ext + 1 - list;
    }
    else
    {
        /* the folder and then the names, each with a NUL, and one more NUL */
        lstrcpyW( list, folder );
        dest = list + lstrlenW( list ) + 1;
        offset = dest - list;
        for (i = 0; i < count; i++)
        {
            lstrcpyW( dest, PathFindFileNameW( reply.paths[i] ) );
            dest += lstrlenW( dest ) + 1;
        }
        *dest++ = 0;
        length = dest - list;
        base = list + offset;
        ext = base + lstrlenW( base );
    }

    size = info->unicode ? length : WideCharToMultiByte( CP_ACP, 0, list, length, NULL, 0, NULL, NULL );
    if (size > ofn->nMaxFile)
    {
        /* as Windows does: the size that is needed, in the first two bytes of the buffer */
        *(WORD *)ofn->lpstrFile = size;
        COMDLG32_SetCommDlgExtendedError( FNERR_BUFFERTOOSMALL );
        goto done;
    }

    if (info->unicode)
    {
        memcpy( ofn->lpstrFile, list, length * sizeof(WCHAR) );
        ofn->nFileOffset = offset;
        ofn->nFileExtension = ext_offset;
        if (ofn->lpstrFileTitle && ofn->nMaxFileTitle)
            lstrcpynW( ofn->lpstrFileTitle, base, ofn->nMaxFileTitle );
    }
    else
    {
        WideCharToMultiByte( CP_ACP, 0, list, length, ofnA->lpstrFile, ofnA->nMaxFile, NULL, NULL );
        ofn->nFileOffset = WideCharToMultiByte( CP_ACP, 0, list, offset, NULL, 0, NULL, NULL );
        ofn->nFileExtension = !ext_offset ? 0 :
            WideCharToMultiByte( CP_ACP, 0, list, ext_offset, NULL, 0, NULL, NULL );
        if (ofnA->lpstrFileTitle && ofnA->nMaxFileTitle)
        {
            WideCharToMultiByte( CP_ACP, 0, base, -1, ofnA->lpstrFileTitle, ofnA->nMaxFileTitle, NULL, NULL );
            ofnA->lpstrFileTitle[ofnA->nMaxFileTitle - 1] = 0;
        }
    }

    ofn->Flags &= ~(OFN_READONLY | OFN_EXTENSIONDIFFERENT);
    if (count == 1 && info->defext && *info->defext && lstrcmpiW( info->defext, *ext ? ext + 1 : ext ))
        ofn->Flags |= OFN_EXTENSIONDIFFERENT;
    if (filters && reply.filter_index && reply.filter_index <= filters) ofn->nFilterIndex = reply.filter_index;
    SetCurrentDirectoryW( folder );     /* GetFileDialog95 puts it back for OFN_NOCHANGEDIR */
    *ret = TRUE;

done:
    bugos_free( list );
    bugos_free( folder );
    bugos_free_reply( &reply );
    return TRUE;
}

'''

CLASSIC_CALL = r'''    {
        BOOL bugos_ret;

        if (bugos_classic_dialog( fodInfos, &bugos_ret )) return bugos_ret;
    }

'''

ITEM = INCLUDE + r'''
/* BugOS: the BugOS file window instead of this dialog. FALSE: show Wine's dialog. */
static BOOL bugos_item_dialog( FileDialogImpl *This, HWND owner, HRESULT *result )
{
    BOOL save = This->dlg_type == ITEMDLG_TYPE_SAVE;
    BOOL folders = !!(This->options & FOS_PICKFOLDERS);
    BOOL multiple = !save && (This->options & FOS_ALLOWMULTISELECT);
    IShellItem *start = This->psi_setfolder ? This->psi_setfolder : This->psi_defaultfolder;
    WCHAR *start_dir = NULL, *name_dir = NULL, *button = NULL, *folder, *base, *p, *q;
    const WCHAR *name = NULL;
    struct bugos_request req = { 0 };
    struct bugos_reply reply;
    LPITEMIDLIST *pidls, folder_pidl;
    IShellFolder *desktop;
    enum bugos_answer answer;
    UINT i, count, index;
    HRESULT hr;

    /* controls of the program's own can only be shown by Wine's dialog */
    if (!list_empty( &This->cctrls )) return FALSE;
    if (This->hmenu_opendropdown && GetMenuItemCount( This->hmenu_opendropdown ) > 0) return FALSE;

    if (This->filterspec_count && !folders)
    {
        if (!(req.filters = bugos_alloc( This->filterspec_count * 2 * sizeof(*req.filters) ))) return FALSE;
        for (i = 0; i < This->filterspec_count; i++)
        {
            req.filters[i * 2] = This->filterspecs[i].pszName;
            req.filters[i * 2 + 1] = This->filterspecs[i].pszSpec;
        }
        req.filter_count = This->filterspec_count;
        req.filter_index = This->filetypeindex + 1;
    }

    if (start && FAILED(IShellItem_GetDisplayName( start, SIGDN_FILESYSPATH, &start_dir ))) start_dir = NULL;
    req.dir = start_dir;
    req.dir_fixed = start_dir && This->psi_setfolder;

    if (This->set_filename && This->set_filename[0])
    {
        for (p = base = This->set_filename; *p; p++)
            if (*p == '\\' || *p == '/' || *p == ':') base = p + 1;
        if (base != This->set_filename && (name_dir = bugos_alloc( (base - This->set_filename + 1) * sizeof(WCHAR) )))
        {
            memcpy( name_dir, This->set_filename, (base - This->set_filename) * sizeof(WCHAR) );
            req.dir = name_dir;
            req.dir_fixed = TRUE;
        }
        if (*base && !wcspbrk( base, L"*?" )) name = base;
    }

    if (This->custom_okbutton && (button = bugos_alloc( (lstrlenW( This->custom_okbutton ) + 1) * sizeof(WCHAR) )))
    {
        for (p = This->custom_okbutton, q = button; *p; p++) if (*p != '&') *q++ = *p;
    }

    req.mode = folders ? "folder" : save ? "save" : multiple ? "open-multiple" : "open";
    req.title = This->custom_title;
    req.name = name;
    req.button = button;
    req.ending = This->default_ext;
    req.extend = req.filter_count || This->default_ext;

    for (;;)
    {
        answer = bugos_choose( owner, &req, &reply );
        if (answer == BUGOS_UNAVAILABLE) break;
        if (answer == BUGOS_CANCELLED)
        {
            *result = HRESULT_FROM_WIN32(ERROR_CANCELLED);
            break;
        }

        *result = E_FAIL;
        count = multiple ? reply.count : 1;
        if (!(pidls = bugos_alloc( count * sizeof(*pidls) ))) break;
        for (i = 0; i < count; i++) pidls[i] = SHSimpleIDListFromPath( reply.paths[i] );

        if (This->psia_results)
        {
            IShellItemArray_Release( This->psia_results );
            This->psia_results = NULL;
        }
        if (SUCCEEDED(hr = SHGetDesktopFolder( &desktop )))
        {
            hr = SHCreateShellItemArray( NULL, desktop, count, (PCUITEMID_CHILD_ARRAY)pidls, &This->psia_results );
            IShellFolder_Release( desktop );
        }
        for (i = 0; i < count; i++) ILFree( pidls[i] );
        bugos_free( pidls );
        if (FAILED(hr))
        {
            bugos_free_reply( &reply );
            break;
        }

        /* the folder the user was in, for programs that ask with GetFolder */
        base = PathFindFileNameW( reply.paths[0] );
        if ((folder = bugos_alloc( (base - reply.paths[0] + 1) * sizeof(WCHAR) )))
        {
            memcpy( folder, reply.paths[0], (base - reply.paths[0]) * sizeof(WCHAR) );
            if ((folder_pidl = SHSimpleIDListFromPath( folder )))
            {
                if (This->psi_folder) IShellItem_Release( This->psi_folder );
                This->psi_folder = NULL;
                SHCreateItemFromIDList( folder_pidl, &IID_IShellItem, (void **)&This->psi_folder );
                ILFree( folder_pidl );
            }
            bugos_free( folder );
        }

        set_file_name( This, base );
        index = reply.filter_index;
        if (req.filter_count && index && index <= This->filterspec_count && index - 1 != This->filetypeindex)
        {
            This->filetypeindex = index - 1;
            set_current_filter( This, This->filterspecs[This->filetypeindex].pszSpec );
            events_OnTypeChange( This );
        }
        bugos_free_reply( &reply );

        if (events_OnFileOk( This ) == S_OK)
        {
            *result = S_OK;
            break;
        }
        /* the program does not take this choice (it says why itself): ask again */
        req.name = NULL;
        if (req.filter_count) req.filter_index = This->filetypeindex + 1;
    }

    bugos_free( req.filters );
    bugos_free( name_dir );
    bugos_free( button );
    CoTaskMemFree( start_dir );
    return answer != BUGOS_UNAVAILABLE;
}

'''

ITEM_CALL = r'''
    {
        HRESULT bugos_result;

        if (bugos_item_dialog( This, hwndOwner, &bugos_result )) return bugos_result;
    }
'''

FOLDER = INCLUDE + r'''
#include "shlwapi.h"
/* BugOS: programs choose the selected folder with a message to the dialog window; this window takes those. */
static LRESULT CALLBACK bugos_folder_proc( HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam )
{
    WCHAR *start = (WCHAR *)GetWindowLongPtrW( hwnd, GWLP_USERDATA );

    if (start && (msg == BFFM_SETSELECTIONW || msg == BFFM_SETSELECTIONA))
    {
        if (!wparam) SHGetPathFromIDListW( (LPCITEMIDLIST)lparam, start );
        else if (msg == BFFM_SETSELECTIONW) lstrcpynW( start, (const WCHAR *)lparam, MAX_PATH );
        else MultiByteToWideChar( CP_ACP, 0, (const char *)lparam, -1, start, MAX_PATH );
        return 0;
    }
    return DefWindowProcW( hwnd, msg, wparam, lparam );
}

/* BugOS: the BugOS file window instead of the folder tree. FALSE: show Wine's dialog. */
static BOOL bugos_browse_folder( BROWSEINFOW *info, LPITEMIDLIST *pidl )
{
    static const WCHAR class_name[] = L"BugOSFolderProxy";
    struct bugos_request req = { 0 };
    struct bugos_reply reply;
    enum bugos_answer answer;
    WCHAR start[MAX_PATH] = { 0 };
    WNDCLASSW class = { 0 };
    HWND proxy;

    /* these want something else than a folder */
    if (info->ulFlags & (BIF_BROWSEINCLUDEFILES | BIF_BROWSEFORCOMPUTER | BIF_BROWSEFORPRINTER)) return FALSE;

    if (info->pidlRoot) SHGetPathFromIDListW( info->pidlRoot, start );
    if (info->lpfn)
    {
        class.lpfnWndProc = bugos_folder_proc;
        class.hInstance = shell32_hInstance;
        class.lpszClassName = class_name;
        RegisterClassW( &class );
        if ((proxy = CreateWindowExW( 0, class_name, NULL, WS_POPUP, 0, 0, 0, 0, info->hwndOwner, NULL,
                                      shell32_hInstance, NULL )))
        {
            SetWindowLongPtrW( proxy, GWLP_USERDATA, (LONG_PTR)start );
            info->lpfn( proxy, BFFM_INITIALIZED, 0, info->lParam );
            DestroyWindow( proxy );
        }
    }

    req.mode = "folder";
    req.title = info->lpszTitle;
    req.dir = start[0] ? start : NULL;
    req.dir_fixed = !!req.dir;

    answer = bugos_choose( info->hwndOwner, &req, &reply );
    if (answer == BUGOS_UNAVAILABLE) return FALSE;

    *pidl = NULL;
    if (answer == BUGOS_CHOSEN)
    {
        *pidl = ILCreateFromPathW( reply.paths[0] );
        if (*pidl && info->pszDisplayName)
            lstrcpynW( info->pszDisplayName, PathFindFileNameW( reply.paths[0] ), MAX_PATH );
        info->iImage = 0;
        bugos_free_reply( &reply );
    }
    return TRUE;
}

'''

FOLDER_CALL = r'''    {
        LPITEMIDLIST bugos_pidl;

        if (bugos_browse_folder( lpbi, &bugos_pidl )) return bugos_pidl;
    }

'''

EXPLORER = INCLUDE + r'''
/* BugOS: folders open in BugOS Files. FALSE: show Wine's own window (a place that is not a folder on disk). */
static BOOL bugos_open_in_files( const parameters_struct *params )
{
    if (params->selection[0])
        return PathFileExistsW( params->selection ) && bugos_show_folder( params->selection, TRUE );
    if (params->root[0])
        return PathIsDirectoryW( params->root ) && bugos_show_folder( params->root, FALSE );
    return bugos_show_folder( NULL, FALSE );
}

'''

EXPLORER_CALL = "    if (bugos_open_in_files(&parameters)) return 0;\n"

#: file: [(text to find (once), text to put there, before it (True) or after it (False))]
PLACES = {
    "dlls/comdlg32/filedlg.c": [
        ("static BOOL GetFileName95(FileOpenDlgInfos *fodInfos)\n{\n", CLASSIC, True),
        ("    /* Create the dialog from a template */\n", CLASSIC_CALL, True),
    ],
    "dlls/comdlg32/itemdlg.c": [
        ("static HRESULT create_dialog(FileDialogImpl *This, HWND parent)\n{\n", ITEM, True),
        ("    This->opendropdown_has_selection = FALSE;\n\n    return create_dialog(This, hwndOwner);\n",
         ITEM_CALL, True),
    ],
    "dlls/shell32/brsfolder.c": [
        ("/*************************************************************************\n"
         " * SHBrowseForFolderA [SHELL32.@]\n", FOLDER, True),
        ("    info.hWnd = 0;\n    info.pidlRet = NULL;\n    info.lpBrowseInfo = lpbi;\n", FOLDER_CALL, True),
    ],
    "programs/explorer/explorer.c": [
        ("int WINAPI wWinMain(HINSTANCE hinstance,\n", EXPLORER, True),
        ("    if(parameters.root[0] && !PathIsDirectoryW(parameters.root))\n", EXPLORER_CALL, True),
    ],
}


def patched(source: Path) -> dict[Path, str]:
    """Every file with the BugOS parts in it. Raises ValueError when a place is not there."""
    out: dict[Path, str] = {}
    for name, places in PLACES.items():
        path = source / name
        text = path.read_text(encoding="utf-8")
        if "bugos_dialog.h" in text:
            raise ValueError(f"{name} already has the BugOS parts")
        for find, add, before in places:
            if text.count(find) != 1:
                raise ValueError(f"{name}: expected once, found {text.count(find)} times: {find.splitlines()[0]!r}")
            text = text.replace(find, add + find if before else find + add)
        out[path] = text
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    source = Path(sys.argv[1])
    try:
        files = patched(source)
    except (OSError, ValueError) as error:
        print(f"wine-dialogs: {error}", file=sys.stderr)
        return 1
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    shutil.copyfile(HERE / "bugos_dialog.h", source / "include/wine/bugos_dialog.h")
    return 0


if __name__ == "__main__":
    sys.exit(main())
